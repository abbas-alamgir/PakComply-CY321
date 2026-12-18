"""
Windows checks for the PakComply agent (BUILD_SPEC 8.9). Read-only: settings only.

Each check runs one PowerShell command whose output is converted to JSON. A
check that fails (for example because it needs admin rights) is reported as
{"status": "unknown", "error": "..."}; the agent never crashes.
The parse_* functions are pure so they can be tested on any platform.
"""
from __future__ import annotations

import json
import re
import subprocess  # nosec B404 - runs fixed PowerShell commands only, never user input
from datetime import UTC, datetime

TIMEOUT = 60
POWERSHELL = ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command']

CMD_BITLOCKER = 'Get-BitLockerVolume -MountPoint C: -ErrorAction Stop | Select-Object ProtectionStatus,VolumeStatus'
CMD_DEVICE_ENCRYPTION = (
    "Get-CimInstance -Namespace root/cimv2/Security/MicrosoftVolumeEncryption -ClassName Win32_EncryptableVolume "
    "-Filter \"DriveLetter='C:'\" -ErrorAction Stop | Select-Object ProtectionStatus"
)
CMD_OS = 'Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber'
CMD_PATCH = (
    '$s = New-Object -ComObject Microsoft.Update.Session; $h = $s.CreateUpdateSearcher(); '
    '$n = $h.GetTotalHistoryCount(); '
    'if ($n -gt 0) { $h.QueryHistory(0, [Math]::Min($n, 100)) | Where-Object { $_.ResultCode -eq 2 } | '
    "Sort-Object Date -Descending | Select-Object -First 1 | ForEach-Object { $_.Date.ToString('o') } }"
)
CMD_HOTFIX = (
    'Get-HotFix | Where-Object InstalledOn | Sort-Object InstalledOn -Descending | Select-Object -First 1 | '
    "ForEach-Object { $_.InstalledOn.ToString('o') }"
)
CMD_FIREWALL = 'Get-NetFirewallProfile | Select-Object Name,Enabled'
CMD_AV = ('Get-MpComputerStatus -ErrorAction Stop | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,'
          "@{n='AntivirusSignatureLastUpdated';e={$_.AntivirusSignatureLastUpdated.ToUniversalTime().ToString('o')}}")
CMD_SCREEN_LOCK = (
    "$p = Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System' "
    '-ErrorAction SilentlyContinue; '
    "$d = Get-ItemProperty 'HKCU:\\Control Panel\\Desktop' -ErrorAction SilentlyContinue; "
    '[pscustomobject]@{InactivityTimeoutSecs=$p.InactivityTimeoutSecs; ScreenSaveActive=$d.ScreenSaveActive; '
    'ScreenSaveIsSecure=$d.ScreenSaveIsSecure; ScreenSaveTimeOut=$d.ScreenSaveTimeOut}'
)
CMD_ADMINS = 'Get-LocalGroupMember -Group Administrators -ErrorAction Stop | Select-Object Name'


class CheckError(RuntimeError):
    pass


def run_ps(command: str, runner=subprocess.run):
    """Run one fixed PowerShell command and return its output parsed from JSON (None when empty)."""
    proc = runner(POWERSHELL + [f'{command} | ConvertTo-Json -Compress -Depth 3'],  # nosec B603
                  capture_output=True, text=True, timeout=TIMEOUT)
    if proc.returncode != 0:
        raise CheckError((proc.stderr or 'PowerShell failed').strip().splitlines()[0][:300])
    out = (proc.stdout or '').strip()
    return json.loads(out) if out else None


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _on(value) -> bool:
    return value in (1, True, '1', 'On', 'True', 'true')


_MS_DATE = re.compile(r'/Date\((-?\d+)\)/')


def to_iso(value) -> str | None:
    """PowerShell 5.1 serialises dates as /Date(ms)/; newer versions as ISO text."""
    if value in (None, ''):
        return None
    m = _MS_DATE.search(str(value))
    if m:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=UTC).isoformat()
    return str(value)


def parse_bitlocker(obj) -> dict:
    status = (_as_list(obj) or [{}])[0].get('ProtectionStatus')
    return {'status': 'on' if _on(status) else 'off', 'method': 'bitlocker'}


def parse_device_encryption(obj) -> dict:
    status = (_as_list(obj) or [{}])[0].get('ProtectionStatus')
    return {'status': 'on' if _on(status) else 'off', 'method': 'device_encryption'}


def parse_firewall(obj) -> dict:
    return {'profiles': [{'name': str(p.get('Name')), 'enabled': _on(p.get('Enabled'))} for p in _as_list(obj)]}


def parse_antivirus(obj) -> dict:
    obj = obj or {}
    return {'antivirus_enabled': _on(obj.get('AntivirusEnabled')),
            'realtime_enabled': _on(obj.get('RealTimeProtectionEnabled')),
            'signature_updated': to_iso(obj.get('AntivirusSignatureLastUpdated'))}


def _int(value) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def parse_screen_lock(obj) -> dict:
    """Machine policy wins; otherwise a password-protected screen saver counts."""
    obj = obj or {}
    policy = _int(obj.get('InactivityTimeoutSecs'))
    if policy > 0:
        return {'timeout_seconds': policy, 'secure': True, 'source': 'policy'}
    saver_on = str(obj.get('ScreenSaveActive', '')).strip() == '1'
    secure = str(obj.get('ScreenSaveIsSecure', '')).strip() == '1'
    timeout = _int(obj.get('ScreenSaveTimeOut')) if saver_on else 0
    return {'timeout_seconds': timeout, 'secure': secure, 'source': 'screen_saver'}


def parse_os(obj) -> dict:
    obj = obj or {}
    return {'caption': obj.get('Caption', ''), 'version': obj.get('Version', ''), 'build': obj.get('BuildNumber', '')}


def parse_admins(obj) -> dict:
    return {'members': [str(m.get('Name')) for m in _as_list(obj)]}


def _safe(fn) -> dict:
    try:
        return fn()
    except Exception as exc:  # one failing check must not stop the others
        return {'status': 'unknown', 'error': f'{type(exc).__name__}: {exc}'[:300]}


def disk_encryption(ps=run_ps) -> dict:
    """BitLocker; on Windows Home, Device Encryption; if neither exists, 'unsupported'."""
    errors = []
    for cmd, parse in ((CMD_BITLOCKER, parse_bitlocker), (CMD_DEVICE_ENCRYPTION, parse_device_encryption)):
        try:
            return parse(ps(cmd))
        except Exception as exc:
            errors.append(str(exc))
    if any('access' in e.lower() or 'denied' in e.lower() for e in errors):
        return {'status': 'unknown', 'error': 'Run the agent as administrator to read encryption status.'}
    return {'status': 'unsupported', 'error': '; '.join(errors)[:300]}


def last_patch_date(ps=run_ps) -> dict:
    """Windows Update history (COM); Get-HotFix only as a fallback because it misses some updates."""
    try:
        date = ps(CMD_PATCH)
        if date:
            return {'date': to_iso(date), 'source': 'windows_update'}
    except Exception:  # noqa: S110  # nosec B110 - fall back to Get-HotFix below
        pass
    date = ps(CMD_HOTFIX)
    if not date:
        raise CheckError('No installed update was found.')
    return {'date': to_iso(date), 'source': 'hotfix'}


def collect(ps=run_ps) -> dict:
    return {
        'disk_encryption': _safe(lambda: disk_encryption(ps)),
        'os': _safe(lambda: parse_os(ps(CMD_OS))),
        'last_patch_date': _safe(lambda: last_patch_date(ps)),
        'firewall': _safe(lambda: parse_firewall(ps(CMD_FIREWALL))),
        'antivirus': _safe(lambda: parse_antivirus(ps(CMD_AV))),
        'screen_lock': _safe(lambda: parse_screen_lock(ps(CMD_SCREEN_LOCK))),
        'local_admins': _safe(lambda: parse_admins(ps(CMD_ADMINS))),
    }
