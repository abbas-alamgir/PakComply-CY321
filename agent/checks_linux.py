"""
Linux checks for the PakComply agent (BUILD_SPEC 8.9). Read-only: settings only.
Every command is injectable (``sh``) so the parse logic is tested on any OS.
"""
from __future__ import annotations

import json
import re
import subprocess  # nosec B404 - fixed argument lists only, never a shell

from checks_posix import CheckError, epoch_iso, run, safe

CMD_LSBLK = ['lsblk', '--json', '-o', 'NAME,TYPE,FSTYPE,MOUNTPOINT']
CMD_OS_RELEASE = ['cat', '/etc/os-release']
CMD_DPKG = ['stat', '-c', '%Y', '/var/lib/dpkg/status']
CMD_RPM = ['rpm', '-qa', '--last', '--queryformat', '%{INSTALLTIME}\\n']
CMD_PACMAN = ['stat', '-c', '%Y', '/var/lib/pacman/local']
CMD_UFW = ['ufw', 'status']
CMD_FIREWALLD = ['firewall-cmd', '--state']
CMD_CLAMAV = ['systemctl', 'is-active', 'clamav-daemon']
CMD_CLAMDB = ['stat', '-c', '%Y', '/var/lib/clamav/daily.cld']
CMD_CLAMDB_CVD = ['stat', '-c', '%Y', '/var/lib/clamav/daily.cvd']
CMD_IDLE = ['gsettings', 'get', 'org.gnome.desktop.session', 'idle-delay']
CMD_LOCK = ['gsettings', 'get', 'org.gnome.desktop.screensaver', 'lock-enabled']
CMD_SUDO = ['getent', 'group', 'sudo']
CMD_WHEEL = ['getent', 'group', 'wheel']


def _root_encrypted(nodes, crypt_above=False):
    """True/False if '/' is found (inside a LUKS/crypt device or not); None if not found."""
    for node in nodes or []:
        crypt = crypt_above or node.get('type') == 'crypt' or node.get('fstype') == 'crypto_LUKS'
        if node.get('mountpoint') == '/' or '/' in (node.get('mountpoints') or []):
            return crypt
        found = _root_encrypted(node.get('children'), crypt)
        if found is not None:
            return found
    return None


def parse_lsblk(out: str) -> dict:
    found = _root_encrypted(json.loads(out).get('blockdevices'))
    if found is None:
        raise CheckError('The root file system was not found in lsblk output.')
    return {'status': 'on' if found else 'off', 'method': 'luks'}


def parse_os_release(out: str) -> dict:
    info = {k: v.strip('"') for k, v in re.findall(r'^(\w+)=(.*)$', out, re.MULTILINE)}
    return {'caption': info.get('PRETTY_NAME') or info.get('NAME', 'Linux'), 'version': info.get('VERSION_ID', ''),
            'build': info.get('ID', '')}


def last_patch_date(sh) -> dict:
    """The package manager's last change: dpkg, then rpm, then pacman."""
    for cmd, source in ((CMD_DPKG, 'dpkg'), (CMD_RPM, 'rpm'), (CMD_PACMAN, 'pacman')):
        try:
            out = run(cmd, sh)
        except CheckError:
            continue
        if out.strip():
            stamps = [int(x) for x in out.split() if x.isdigit()]
            if stamps:
                return {'date': epoch_iso(str(max(stamps))), 'source': source}
    raise CheckError('No supported package manager was found.')


def firewall(sh) -> dict:
    try:
        out = run(CMD_UFW, sh)
        return {'profiles': [{'name': 'ufw', 'enabled': 'status: active' in out.lower()}]}
    except CheckError:
        pass
    out = run(CMD_FIREWALLD, sh, ok_codes=(0, 252))
    return {'profiles': [{'name': 'firewalld', 'enabled': out.strip() == 'running'}]}


def antivirus(sh) -> dict:
    """ClamAV daemon and its database age. No antivirus gives 'unknown' (needs evidence)."""
    try:
        state = run(CMD_CLAMAV, sh, ok_codes=(0, 3, 4)).strip().splitlines()[0]
    except (CheckError, IndexError):
        state = ''
    updated = None
    for cmd in (CMD_CLAMDB, CMD_CLAMDB_CVD):
        try:
            updated = epoch_iso(run(cmd, sh))
            break
        except CheckError:
            continue
    if state != 'active' and updated is None:
        raise CheckError('No supported antivirus (ClamAV) was found.')
    return {'antivirus_enabled': state == 'active', 'realtime_enabled': state == 'active',
            'signature_updated': updated, 'product': 'ClamAV'}


def screen_lock(sh) -> dict:
    """GNOME settings: idle-delay (seconds, 0 = never) and lock-enabled."""
    numbers = re.findall(r'\b\d+\b', run(CMD_IDLE, sh).replace('uint32', ''))
    idle = int(numbers[-1]) if numbers else 0
    secure = run(CMD_LOCK, sh).strip() == 'true'
    return {'timeout_seconds': idle, 'secure': secure, 'source': 'gnome'}


def admins(sh) -> dict:
    members: list[str] = []
    for cmd in (CMD_SUDO, CMD_WHEEL):
        try:
            line = run(cmd, sh, ok_codes=(0,))
        except CheckError:
            continue
        members += [m for m in line.strip().split(':')[-1].split(',') if m]
    return {'members': sorted(set(members))}


def collect(sh=None) -> dict:
    sh = sh or subprocess.run
    return {
        'disk_encryption': safe(lambda: parse_lsblk(run(CMD_LSBLK, sh))),
        'os': safe(lambda: parse_os_release(run(CMD_OS_RELEASE, sh))),
        'last_patch_date': safe(lambda: last_patch_date(sh)),
        'firewall': safe(lambda: firewall(sh)),
        'antivirus': safe(lambda: antivirus(sh)),
        'screen_lock': safe(lambda: screen_lock(sh)),
        'local_admins': safe(lambda: admins(sh)),
    }
