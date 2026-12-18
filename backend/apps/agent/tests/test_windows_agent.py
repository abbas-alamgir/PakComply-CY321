"""
The Windows agent (agent/), tested on any OS: PowerShell is replaced by canned
JSON, and HTTP by the Django test client, so a real agent report goes through
the real enrolment and report endpoints.
"""
import importlib
import io
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from apps.agent.tests.test_phase6_agent import AgentBase

AGENT_DIR = Path(__file__).resolve().parents[4] / 'agent'
sys.path.insert(0, str(AGENT_DIR))
checks_windows = importlib.import_module('checks_windows')
pakcomply_agent = importlib.import_module('pakcomply_agent')

HOME_EDITION = {
    checks_windows.CMD_OS: {'Caption': 'Microsoft Windows 11 Home', 'Version': '10.0.22631', 'BuildNumber': '22631'},
    checks_windows.CMD_PATCH: '2026-12-10T08:00:00.0000000+05:00',
    checks_windows.CMD_FIREWALL: [{'Name': 'Domain', 'Enabled': 1}, {'Name': 'Private', 'Enabled': 1},
                                  {'Name': 'Public', 'Enabled': 0}],
    checks_windows.CMD_AV: {'AntivirusEnabled': True, 'RealTimeProtectionEnabled': True,
                            'AntivirusSignatureLastUpdated': '/Date(1797000000000)/'},
    checks_windows.CMD_SCREEN_LOCK: {'InactivityTimeoutSecs': None, 'ScreenSaveActive': '1',
                                     'ScreenSaveIsSecure': '1', 'ScreenSaveTimeOut': '600'},
    checks_windows.CMD_ADMINS: [{'Name': 'PC\\Administrator'}, {'Name': 'PC\\ali'}],
}


def fake_ps(outputs):
    def ps(cmd):
        if cmd not in outputs:
            raise checks_windows.CheckError(f'The term is not recognized: {cmd.split()[0]}')
        value = outputs[cmd]
        if isinstance(value, Exception):
            raise value
        return value
    return ps


class ParserTests(SimpleTestCase):
    def test_collect_on_windows_home(self):
        result = checks_windows.collect(fake_ps(HOME_EDITION))
        self.assertEqual(result['disk_encryption']['status'], 'unsupported')
        self.assertEqual(result['firewall']['profiles'][2], {'name': 'Public', 'enabled': False})
        self.assertTrue(result['antivirus']['signature_updated'].startswith('2026-'))
        self.assertEqual(result['screen_lock'], {'timeout_seconds': 600, 'secure': True, 'source': 'screen_saver'})
        self.assertEqual(result['last_patch_date']['source'], 'windows_update')
        self.assertEqual(result['local_admins']['members'], ['PC\\Administrator', 'PC\\ali'])

    def test_bitlocker_and_device_encryption(self):
        on = {**HOME_EDITION, checks_windows.CMD_BITLOCKER: {'ProtectionStatus': 1, 'VolumeStatus': 1}}
        self.assertEqual(checks_windows.disk_encryption(fake_ps(on)), {'status': 'on', 'method': 'bitlocker'})
        dev = {**HOME_EDITION, checks_windows.CMD_DEVICE_ENCRYPTION: {'ProtectionStatus': 0}}
        self.assertEqual(checks_windows.disk_encryption(fake_ps(dev))['status'], 'off')

    def test_access_denied_is_unknown_not_unsupported(self):
        denied = checks_windows.CheckError('Access denied')
        ps = fake_ps({checks_windows.CMD_BITLOCKER: denied, checks_windows.CMD_DEVICE_ENCRYPTION: denied})
        self.assertEqual(checks_windows.disk_encryption(ps)['status'], 'unknown')

    def test_a_failing_check_never_crashes_the_agent(self):
        result = checks_windows.collect(fake_ps({}))
        self.assertEqual(result['firewall']['status'], 'unknown')
        self.assertEqual(result['antivirus']['status'], 'unknown')

    def test_policy_timeout_wins_over_screen_saver(self):
        parsed = checks_windows.parse_screen_lock({'InactivityTimeoutSecs': 300, 'ScreenSaveActive': '0'})
        self.assertEqual(parsed['timeout_seconds'], 300)
        self.assertEqual(checks_windows.parse_screen_lock({'ScreenSaveActive': '0'})['timeout_seconds'], 0)

    def test_hotfix_fallback(self):
        ps = fake_ps({checks_windows.CMD_PATCH: None, checks_windows.CMD_HOTFIX: '2026-11-01T00:00:00'})
        self.assertEqual(checks_windows.last_patch_date(ps)['source'], 'hotfix')

    def test_run_ps_parses_json_and_reports_errors(self):
        ok = lambda *a, **k: SimpleNamespace(returncode=0, stdout='{"Caption": "Windows"}', stderr='')  # noqa: E731
        self.assertEqual(checks_windows.run_ps('x', runner=ok), {'Caption': 'Windows'})
        bad = lambda *a, **k: SimpleNamespace(returncode=1, stdout='', stderr='Access denied\nmore')  # noqa: E731
        with self.assertRaisesMessage(checks_windows.CheckError, 'Access denied'):
            checks_windows.run_ps('x', runner=bad)

    def test_server_must_use_https_unless_local(self):
        self.assertEqual(pakcomply_agent.check_server('https://p.example.pk/'), 'https://p.example.pk')
        self.assertEqual(pakcomply_agent.check_server('http://localhost:8000'), 'http://localhost:8000')
        with self.assertRaises(SystemExit):
            pakcomply_agent.check_server('http://p.example.pk')


class DjangoOpener:
    """Stands in for urllib.request.urlopen and sends the request to the Django test client."""

    def __init__(self):
        self.client = APIClient()

    def __call__(self, request, timeout=None):
        path = request.full_url.split('localhost:8000', 1)[1]
        headers = {'HTTP_AUTHORIZATION': request.headers['Authorization']} if 'Authorization' in request.headers else {}
        resp = self.client.post(path, data=request.data, content_type='application/json', **headers)
        if resp.status_code >= 400:
            raise pakcomply_agent.urllib.error.HTTPError(request.full_url, resp.status_code, 'error', {},
                                                         io.BytesIO(resp.content))
        return mock.MagicMock(__enter__=lambda s: SimpleNamespace(read=lambda: resp.content), __exit__=lambda *a: None)


class EndToEndTests(AgentBase):
    def test_enrol_and_report_from_windows_home(self):
        opener = DjangoOpener()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'agent.json'
            pakcomply_agent.enroll('http://localhost:8000', self.code(), opener=opener, path=path)
            self.assertIn('token', json.loads(path.read_text()))
            checks = checks_windows.collect(fake_ps(HOME_EDITION))
            answer = pakcomply_agent.report(opener=opener, path=path, checks=checks)
        self.assertEqual(answer['results']['T-DEV-DISK-ENC'], 'needs_evidence')
        self.assertEqual(answer['results']['T-DEV-FIREWALL'], 'fail')
        self.assertEqual(answer['results']['T-DEV-SCREENLOCK'], 'pass')

    def test_bad_code_stops_with_a_message(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SystemExit):
            pakcomply_agent.enroll('http://localhost:8000', 'AAAA-BBBB-CCCC', opener=DjangoOpener(),
                                   path=Path(tmp) / 'agent.json')
