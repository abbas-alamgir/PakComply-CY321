"""
Phase 8 done-when: the macOS and Linux agents report all their checks against
a mocked command runner, through the real enrolment and report endpoints.
"""
import importlib
import json
import subprocess
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from apps.agent.tests.test_phase6_agent import AgentBase
from apps.agent.tests.test_windows_agent import AGENT_DIR, DjangoOpener  # noqa: F401 - puts agent/ on sys.path

checks_macos = importlib.import_module('checks_macos')
checks_linux = importlib.import_module('checks_linux')
checks_posix = importlib.import_module('checks_posix')
pakcomply_agent = importlib.import_module('pakcomply_agent')

ALL_CHECKS = {'disk_encryption', 'os', 'last_patch_date', 'firewall', 'antivirus', 'screen_lock', 'local_admins'}
DEVICE_TESTS = {'T-DEV-DISK-ENC', 'T-DEV-FIREWALL', 'T-DEV-AV', 'T-DEV-PATCH-30', 'T-DEV-SCREENLOCK'}


def ago(days):
    return str(int(time.time() - days * 86400))


def runner(outputs):
    """A fake subprocess.run: outputs maps a command tuple to stdout, or to (returncode, stdout, stderr)."""
    calls = []

    def run(args, **kwargs):
        calls.append(tuple(args))
        out = outputs.get(tuple(args))
        if out is None:
            raise FileNotFoundError(args[0])
        rc, stdout, stderr = out if isinstance(out, tuple) else (0, out, '')
        return subprocess.CompletedProcess(args, rc, stdout, stderr)
    run.calls = calls
    return run


def k(cmd):
    return tuple(cmd)


SOON = (datetime.now(UTC) - timedelta(days=3)).strftime('%m/%d/%Y')
MACOS = {
    k(checks_macos.CMD_FILEVAULT): 'FileVault is On.\n',
    k(checks_macos.CMD_SW_VERS): 'ProductName:\t\tmacOS\nProductVersion:\t\t15.2\nBuildVersion:\t\t24C101\n',
    k(checks_macos.CMD_HISTORY): ('Display Name                Version    Date\n------------\n'
                                  f'macOS Sequoia 15.2          15.2       {SOON}, 10:12:01\n'
                                  'XProtectPayloads            150        01/02/2026, 09:00:00\n'),
    k(checks_macos.CMD_FIREWALL): 'Firewall is enabled. (State = 1)\n',
    k(checks_macos.CMD_GATEKEEPER): 'assessments enabled\n',
    k(checks_macos.CMD_XPROTECT): ago(2) + '\n',
    k(checks_macos.CMD_LOCK_DELAY): (0, '', 'screenLock delay is 5 seconds\n'),
    k(checks_macos.CMD_IDLE): '300\n',
    k(checks_macos.CMD_ADMINS): 'GroupMembership: root ali\n',
}
LSBLK = {'blockdevices': [{'name': 'nvme0n1', 'type': 'disk', 'fstype': None, 'mountpoint': None, 'children': [
    {'name': 'nvme0n1p1', 'type': 'part', 'fstype': 'vfat', 'mountpoint': '/boot/efi'},
    {'name': 'nvme0n1p2', 'type': 'part', 'fstype': 'crypto_LUKS', 'mountpoint': None, 'children': [
        {'name': 'luks-root', 'type': 'crypt', 'fstype': 'ext4', 'mountpoint': '/'}]}]}]}
LINUX = {
    k(checks_linux.CMD_LSBLK): json.dumps(LSBLK),
    k(checks_linux.CMD_OS_RELEASE): 'NAME="Ubuntu"\nVERSION_ID="24.04"\nID=ubuntu\nPRETTY_NAME="Ubuntu 24.04.1 LTS"\n',
    k(checks_linux.CMD_DPKG): ago(45),
    k(checks_linux.CMD_UFW): 'Status: active\n',
    k(checks_linux.CMD_CLAMAV): 'active\n',
    k(checks_linux.CMD_CLAMDB): ago(1),
    k(checks_linux.CMD_IDLE): 'uint32 600\n',
    k(checks_linux.CMD_LOCK): 'true\n',
    k(checks_linux.CMD_SUDO): 'sudo:x:27:ali,bilal\n',
    k(checks_linux.CMD_WHEEL): (2, '', ''),
}


class MacOSParserTests(SimpleTestCase):
    def test_collect_reports_every_check(self):
        c = checks_macos.collect(runner(MACOS))
        self.assertEqual(set(c), ALL_CHECKS)
        self.assertNotIn('unknown', json.dumps(c))
        self.assertEqual(c['disk_encryption'], {'status': 'on', 'method': 'filevault'})
        self.assertEqual(c['os']['version'], '15.2')
        self.assertTrue(c['last_patch_date']['date'].startswith(
            (datetime.now(UTC) - timedelta(days=3)).strftime('%Y-%m-%d')))
        self.assertEqual(c['firewall']['profiles'], [{'name': 'application_firewall', 'enabled': True}])
        self.assertEqual(c['screen_lock'], {'timeout_seconds': 305, 'secure': True, 'source': 'screensaver'})
        self.assertEqual(c['local_admins']['members'], ['root', 'ali'])

    def test_off_states(self):
        self.assertEqual(checks_macos.parse_filevault('FileVault is Off.')['status'], 'off')
        self.assertFalse(checks_macos.parse_firewall('Firewall is disabled. (State = 0)')['profiles'][0]['enabled'])
        lock = checks_macos.parse_screen_lock('screenLock is off', '300')
        self.assertFalse(lock['secure'])

    def test_missing_tool_or_denied_command_is_unknown(self):
        out = dict(MACOS)
        out[k(checks_macos.CMD_FILEVAULT)] = (1, '', 'fdesetup: must be run as root')
        del out[k(checks_macos.CMD_ADMINS)]
        c = checks_macos.collect(runner(out))
        self.assertEqual(c['disk_encryption']['status'], 'unknown')
        self.assertIn('root', c['disk_encryption']['error'])
        self.assertEqual(c['local_admins']['status'], 'unknown')
        self.assertEqual(c['os']['version'], '15.2')  # the others still ran


class LinuxParserTests(SimpleTestCase):
    def test_collect_reports_every_check(self):
        run = runner(LINUX)
        c = checks_linux.collect(run)
        self.assertEqual(set(c), ALL_CHECKS)
        self.assertNotIn('unknown', json.dumps(c))
        self.assertEqual(c['disk_encryption'], {'status': 'on', 'method': 'luks'})
        self.assertEqual(c['os']['caption'], 'Ubuntu 24.04.1 LTS')
        self.assertEqual(c['last_patch_date']['source'], 'dpkg')
        self.assertEqual(c['firewall']['profiles'], [{'name': 'ufw', 'enabled': True}])
        self.assertTrue(c['antivirus']['antivirus_enabled'])
        self.assertEqual(c['screen_lock'], {'timeout_seconds': 600, 'secure': True, 'source': 'gnome'})
        self.assertEqual(c['local_admins']['members'], ['ali', 'bilal'])
        for args in run.calls:  # fixed argument lists, never a shell
            self.assertNotIn(args[0], ('sh', 'bash', '/bin/sh'))

    def test_unencrypted_root_and_fallbacks(self):
        plain = {'blockdevices': [{'name': 'sda', 'type': 'disk', 'children': [
            {'name': 'sda1', 'type': 'part', 'fstype': 'ext4', 'mountpoint': '/'}]}]}
        self.assertEqual(checks_linux.parse_lsblk(json.dumps(plain))['status'], 'off')
        out = dict(LINUX)
        del out[k(checks_linux.CMD_DPKG)], out[k(checks_linux.CMD_UFW)]
        out[k(checks_linux.CMD_RPM)] = f'{ago(5)}\n{ago(9)}\n'
        out[k(checks_linux.CMD_FIREWALLD)] = (252, 'not running\n', '')
        c = checks_linux.collect(runner(out))
        self.assertEqual(c['last_patch_date']['source'], 'rpm')
        self.assertEqual(c['firewall']['profiles'], [{'name': 'firewalld', 'enabled': False}])

    def test_no_antivirus_is_unknown_not_fail(self):
        drop = (k(checks_linux.CMD_CLAMAV), k(checks_linux.CMD_CLAMDB))
        out = {key: v for key, v in LINUX.items() if key not in drop}
        self.assertEqual(checks_linux.collect(runner(out))['antivirus']['status'], 'unknown')

    def test_agent_picks_the_module_for_this_os(self):
        with mock.patch.object(pakcomply_agent.platform, 'system', return_value='Linux'), \
                mock.patch.object(checks_linux, 'collect', return_value={'os': {}}) as linux:
            pakcomply_agent.collect()
        linux.assert_called_once()
        with mock.patch.object(pakcomply_agent.platform, 'system', return_value='Darwin'), \
                mock.patch.object(checks_macos, 'collect', return_value={'os': {}}) as mac:
            pakcomply_agent.collect()
        mac.assert_called_once()


class UnixEndToEndTests(AgentBase):
    def _report(self, checks):
        opener = DjangoOpener()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'agent.json'
            pakcomply_agent.enroll('http://localhost:8000', self.code(), opener=opener, path=path)
            return pakcomply_agent.report(opener=opener, path=path, checks=checks)['results']

    def test_macos_reports_all_checks(self):
        results = self._report(checks_macos.collect(runner(MACOS)))
        self.assertTrue(DEVICE_TESTS <= set(results), results)
        for code in DEVICE_TESTS:
            self.assertEqual(results[code], 'pass', code)

    def test_linux_reports_all_checks(self):
        results = self._report(checks_linux.collect(runner(LINUX)))
        self.assertTrue(DEVICE_TESTS <= set(results), results)
        self.assertEqual(results['T-DEV-PATCH-30'], 'fail')  # last package change 45 days ago
        for code in DEVICE_TESTS - {'T-DEV-PATCH-30'}:
            self.assertEqual(results[code], 'pass', code)
