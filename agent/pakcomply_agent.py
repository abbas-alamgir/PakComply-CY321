"""
PakComply agent (BUILD_SPEC 8.9). Read-only: it reads security settings of this
computer and sends them to PakComply. It never reads files, passwords or
browsing data. See docs/agent_privacy.md.

Usage:
  pakcomply-agent enroll --server https://pakcomply.example.pk --code ABCD-EFGH-JKLM [--owner-email a@b.pk]
  pakcomply-agent report            collect and send (run every 6 hours by the scheduled task)
  pakcomply-agent show              print what would be sent, without sending it

Standard library only, so one PyInstaller executable is enough (agent/build_exe.md).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

VERSION = '1.1.0'
TIMEOUT = 30
LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1'}


def config_path() -> Path:
    override = os.environ.get('PAKCOMPLY_AGENT_CONFIG')
    if override:
        return Path(override)
    if platform.system() == 'Windows':
        return Path(os.environ.get('PROGRAMDATA', r'C:\ProgramData')) / 'PakComply' / 'agent.json'
    return Path.home() / '.pakcomply' / 'agent.json'


def load_config(path: Path | None = None) -> dict:
    path = path or config_path()
    if not path.exists():
        raise SystemExit('This computer is not enrolled. Run: pakcomply-agent enroll --server URL --code CODE')
    return json.loads(path.read_text(encoding='utf-8'))


def save_config(config: dict, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding='utf-8')
    if platform.system() != 'Windows':
        path.chmod(0o600)  # the installer restricts the folder ACL on Windows


def check_server(server: str) -> str:
    """HTTPS only, except for a server on this computer (development)."""
    parsed = urlparse(server.rstrip('/'))
    if parsed.scheme == 'https' or (parsed.scheme == 'http' and parsed.hostname in LOCAL_HOSTS):
        return server.rstrip('/')
    raise SystemExit('The server address must start with https://')


def post(server: str, path: str, body: dict, token: str | None = None, opener=urllib.request.urlopen) -> dict:
    headers = {'Content-Type': 'application/json', 'User-Agent': f'PakComply-Agent/{VERSION}'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    request = urllib.request.Request(f'{server}/api/v1/{path}', data=json.dumps(body).encode('utf-8'),  # noqa: S310 - scheme checked in check_server
                                     headers=headers, method='POST')
    try:
        with opener(request, timeout=TIMEOUT) as resp:  # noqa: S310  # nosec B310 - scheme checked in check_server
            return json.loads(resp.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', 'replace')[:500]
        raise SystemExit(f'PakComply answered HTTP {exc.code}: {detail}') from exc


def os_name() -> str:
    return {'Windows': 'Windows', 'Darwin': 'macOS', 'Linux': 'Linux'}.get(platform.system(), platform.system())


def collect() -> dict:
    system = platform.system()
    if system == 'Windows':
        import checks_windows
        return checks_windows.collect()
    if system == 'Darwin':
        import checks_macos
        return checks_macos.collect()
    if system == 'Linux':
        import checks_linux
        return checks_linux.collect()
    raise SystemExit(f'This agent does not support {system}. Supported: Windows, macOS and Linux.')


def build_report(checks: dict) -> dict:
    os_info = checks.get('os') or {}
    return {'hostname': socket.gethostname(), 'os_version': str(os_info.get('version') or platform.version())[:50],
            'agent_version': VERSION, 'checks': checks}


def enroll(server: str, code: str, owner_email: str | None = None, opener=urllib.request.urlopen,
           path: Path | None = None) -> dict:
    server = check_server(server)
    body = {'code': code, 'hostname': socket.gethostname(), 'os': os_name(),
            'os_version': platform.version()[:50], 'agent_version': VERSION}
    if owner_email:
        body['owner_email'] = owner_email
    answer = post(server, 'agent/enroll', body, opener=opener)
    save_config({'server': server, 'device_id': answer['device_id'], 'token': answer['token']}, path)
    return answer


def report(opener=urllib.request.urlopen, path: Path | None = None, checks: dict | None = None) -> dict:
    config = load_config(path)
    body = build_report(checks if checks is not None else collect())
    return post(check_server(config['server']), 'agent/report', body, token=config['token'], opener=opener)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='pakcomply-agent', description='PakComply device agent (read-only).')
    sub = parser.add_subparsers(dest='command', required=True)
    e = sub.add_parser('enroll', help='enrol this computer with a code from your IT admin')
    e.add_argument('--server', required=True)
    e.add_argument('--code', required=True)
    e.add_argument('--owner-email')
    sub.add_parser('report', help='collect settings and send them now')
    sub.add_parser('show', help='print what would be sent, without sending it')
    sub.add_parser('version')
    args = parser.parse_args(argv)

    if args.command == 'enroll':
        answer = enroll(args.server, args.code, args.owner_email)
        hours = answer.get('report_interval_hours', 6)
        print(f"Enrolled. Device id {answer['device_id']}. Reports every {hours} hours.")
    elif args.command == 'report':
        results = report().get('results', {})
        for code, status in sorted(results.items()):
            print(f'{code}: {status}')
    elif args.command == 'show':
        print(json.dumps(build_report(collect()), indent=2))
    else:
        print(VERSION)
    return 0


if __name__ == '__main__':
    sys.exit(main())
