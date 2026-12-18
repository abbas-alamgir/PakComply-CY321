"""
macOS checks for the PakComply agent (BUILD_SPEC 8.9). Read-only: settings only.
Every command is injectable (``sh``) so the parse logic is tested on any OS.
"""
from __future__ import annotations

import re
import subprocess  # nosec B404 - fixed argument lists only, never a shell
from datetime import UTC, datetime

from checks_posix import CheckError, epoch_iso, run, safe

CMD_FILEVAULT = ['fdesetup', 'status']
CMD_SW_VERS = ['sw_vers']
CMD_HISTORY = ['softwareupdate', '--history', '--all']
CMD_FIREWALL = ['/usr/libexec/ApplicationFirewall/socketfilterfw', '--getglobalstate']
CMD_GATEKEEPER = ['spctl', '--status']
CMD_XPROTECT = ['stat', '-f', '%m', '/Library/Apple/System/Library/CoreServices/XProtect.bundle']
CMD_LOCK_DELAY = ['sysadminctl', '-screenLock', 'status']
CMD_IDLE = ['defaults', '-currentHost', 'read', 'com.apple.screensaver', 'idleTime']
CMD_ADMINS = ['dscl', '.', '-read', '/Groups/admin', 'GroupMembership']


def parse_filevault(out: str) -> dict:
    if 'FileVault is On' in out:
        return {'status': 'on', 'method': 'filevault'}
    if 'FileVault is Off' in out:
        return {'status': 'off', 'method': 'filevault'}
    raise CheckError(f'Unexpected fdesetup output: {out[:100]}')


def parse_sw_vers(out: str) -> dict:
    info = dict(re.findall(r'^(\w+):\s*(.+)$', out, re.MULTILINE))
    return {'caption': info.get('ProductName', 'macOS'), 'version': info.get('ProductVersion', ''),
            'build': info.get('BuildVersion', '')}


def parse_history(out: str) -> dict:
    """Newest install date in `softwareupdate --history` (MM/DD/YYYY)."""
    dates = []
    for m, d, y in re.findall(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b', out):
        try:
            dates.append(datetime(int(y), int(m), int(d), tzinfo=UTC))
        except ValueError:
            continue
    if not dates:
        raise CheckError('No installed update was found.')
    return {'date': max(dates).isoformat(), 'source': 'softwareupdate'}


def parse_firewall(out: str) -> dict:
    m = re.search(r'State = (\d)', out)
    enabled = bool(m and m.group(1) in ('1', '2')) or 'enabled' in out.lower()
    return {'profiles': [{'name': 'application_firewall', 'enabled': enabled}]}


def antivirus(sh) -> dict:
    """XProtect is built in and always on; Gatekeeper must be enabled. Signature age = bundle date."""
    gatekeeper = 'enabled' in run(CMD_GATEKEEPER, sh, ok_codes=(0, 1)).lower()
    return {'antivirus_enabled': gatekeeper, 'realtime_enabled': gatekeeper,
            'signature_updated': epoch_iso(run(CMD_XPROTECT, sh)), 'product': 'XProtect'}


def parse_screen_lock(delay_out: str, idle_out: str) -> dict:
    """Locks after idleTime (screen saver) + the password delay; 'off' means no password."""
    text = delay_out.lower()
    if 'screenlock is off' in text or 'screenlock is disabled' in text:
        return {'timeout_seconds': 0, 'secure': False, 'source': 'screensaver'}
    delay = 0 if 'immediate' in text else int((re.search(r'(\d+)\s*seconds', text) or [0, 0])[1])
    try:
        idle = int(idle_out.strip().splitlines()[0])
    except (ValueError, IndexError):
        idle = 0
    if idle <= 0:
        return {'timeout_seconds': 0, 'secure': True, 'source': 'screensaver'}
    return {'timeout_seconds': idle + delay, 'secure': True, 'source': 'screensaver'}


def screen_lock(sh) -> dict:
    delay = run(CMD_LOCK_DELAY, sh)
    try:
        idle = run(CMD_IDLE, sh)
    except CheckError:
        idle = ''  # never set: the screen saver is off
    return parse_screen_lock(delay, idle)


def parse_admins(out: str) -> dict:
    _, _, members = out.partition(':')
    return {'members': members.split()}


def collect(sh=None) -> dict:
    sh = sh or subprocess.run
    return {
        'disk_encryption': safe(lambda: parse_filevault(run(CMD_FILEVAULT, sh))),
        'os': safe(lambda: parse_sw_vers(run(CMD_SW_VERS, sh))),
        'last_patch_date': safe(lambda: parse_history(run(CMD_HISTORY, sh))),
        'firewall': safe(lambda: parse_firewall(run(CMD_FIREWALL, sh))),
        'antivirus': safe(lambda: antivirus(sh)),
        'screen_lock': safe(lambda: screen_lock(sh)),
        'local_admins': safe(lambda: parse_admins(run(CMD_ADMINS, sh))),
    }
