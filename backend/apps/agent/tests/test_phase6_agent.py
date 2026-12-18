"""
Phase 6: agent enrolment, the report endpoint, the device tests and mismatches.

"Done when" (BUILD_SPEC 15, Phase 6):
* an agent report with disk encryption off fails T-DEV-DISK-ENC and, if the
  questionnaire said "yes", creates a Mismatch;
* a report from Windows Home without BitLocker gives needs_evidence;
* a retired device's token is rejected.
"""
from datetime import timedelta
from types import SimpleNamespace

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.agent.models import AgentEnrollCode
from apps.compliance.engine.checks import devices
from apps.compliance.models import Mismatch, TestResult
from apps.compliance.tests.test_phase1_api import Phase1Base, client_for
from apps.compliance.tests.test_phase2_api import member
from apps.core.testing import make_minimal_tenant
from apps.inventory.models import Device, Resource

NOW = timezone.now()


def checks(**overrides):
    base = {
        'disk_encryption': {'status': 'on', 'method': 'bitlocker'},
        'os': {'caption': 'Microsoft Windows 11 Pro', 'version': '10.0.22631', 'build': '22631'},
        'last_patch_date': {'date': (NOW - timedelta(days=5)).date().isoformat()},
        'firewall': {'profiles': [{'name': 'Domain', 'enabled': True}, {'name': 'Private', 'enabled': True},
                                  {'name': 'Public', 'enabled': True}]},
        'antivirus': {'antivirus_enabled': True, 'realtime_enabled': True,
                      'signature_updated': (NOW - timedelta(days=1)).isoformat()},
        'screen_lock': {'timeout_seconds': 600, 'secure': True},
        'local_admins': {'members': ['PC\\Administrator']},
    }
    base.update(overrides)
    return base


class AgentBase(Phase1Base):
    def setUp(self):
        super().setUp()
        self.agent = APIClient()

    def code(self, client=None, **body):
        resp = (client or self.api).post('/api/v1/agent/enroll-code', body, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()['code']

    def enroll(self, code=None, **extra):
        body = {'code': code or self.code(), 'hostname': 'FIELD-PC-01', 'os': 'Windows',
                'os_version': '10.0.22631', 'agent_version': '1.0.0', **extra}
        return self.agent.post('/api/v1/agent/enroll', body, format='json')

    def token(self):
        resp = self.enroll()
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()

    def report(self, token, **check_overrides):
        return self.agent.post('/api/v1/agent/report',
                               {'hostname': 'FIELD-PC-01', 'os_version': '10.0.22631', 'agent_version': '1.0.0',
                                'checks': checks(**check_overrides)},
                               format='json', HTTP_AUTHORIZATION=f'Bearer {token}')


class DoneWhenTests(AgentBase):
    def test_disk_encryption_off_fails_and_a_yes_answer_creates_a_mismatch(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-09', 'yes')
        resp = self.report(self.token()['token'], disk_encryption={'status': 'off', 'method': 'bitlocker'})
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['results']['T-DEV-DISK-ENC'], 'fail')
        m = Mismatch.objects.get(assessment_id=aid, question__code='Q-SEC-09')
        self.assertEqual((m.claimed_value, m.observed_status), ('yes', 'fail'))
        self.assertTrue(self.api.get(f'/api/v1/assessments/{aid}/findings').json())

    def test_no_mismatch_when_the_answer_matches(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-09', 'no')
        self.report(self.token()['token'], disk_encryption={'status': 'off'})
        self.assertFalse(Mismatch.objects.filter(assessment_id=aid).exists())

    def test_windows_home_without_bitlocker_needs_evidence(self):
        resp = self.report(self.token()['token'], disk_encryption={'status': 'unsupported'})
        self.assertEqual(resp.json()['results']['T-DEV-DISK-ENC'], 'needs_evidence')

    def test_retired_device_token_is_rejected(self):
        enrolled = self.token()
        self.assertEqual(self.report(enrolled['token']).status_code, 200)
        resp = self.api.post(f"/api/v1/devices/{enrolled['device_id']}/retire")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(self.report(enrolled['token']).status_code, 401)
        device = Device.objects.get(pk=enrolled['device_id'])
        self.assertFalse(Resource.objects.filter(external_id=device.resource_id).exists())
        latest = TestResult.objects.filter(resource_id=device.resource_id).order_by('-evaluated_at').first()
        self.assertEqual(latest.status, 'not_applicable')


class EnrolmentTests(AgentBase):
    def test_only_hashes_are_stored(self):
        code = self.code()
        enrolled = self.enroll(code).json()
        self.assertFalse(AgentEnrollCode.objects.filter(code_hash=code).exists())
        self.assertNotEqual(Device.objects.get(pk=enrolled['device_id']).agent_token_hash, enrolled['token'])

    def test_code_is_case_and_space_insensitive(self):
        code = self.code()
        self.assertEqual(self.enroll(' ' + code.lower() + ' ').status_code, 201)

    def test_expired_code_is_rejected(self):
        code = self.code()
        AgentEnrollCode.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.enroll(code).status_code, 400)

    def test_code_is_limited_to_max_uses(self):
        code = self.code(max_uses=1)
        self.assertEqual(self.enroll(code).status_code, 201)
        self.assertEqual(self.enroll(code).status_code, 400)

    def test_unknown_code_and_missing_token_are_rejected(self):
        self.assertEqual(self.enroll('AAAA-BBBB-CCCC').status_code, 400)
        self.assertEqual(self.agent.post('/api/v1/agent/report', {}, format='json').status_code, 401)
        self.assertEqual(self.report('forged-token').status_code, 401)

    def test_report_with_unknown_check_is_rejected(self):
        resp = self.agent.post('/api/v1/agent/report', {'hostname': 'x', 'checks': {'browser_history': {}}},
                               format='json', HTTP_AUTHORIZATION=f"Bearer {self.token()['token']}")
        self.assertEqual(resp.status_code, 400)

    def test_report_updates_the_device(self):
        enrolled = self.token()
        self.report(enrolled['token'])
        device = Device.objects.get(pk=enrolled['device_id'])
        self.assertTrue(device.disk_encrypted)
        self.assertIsNotNone(device.agent_last_check)
        self.assertEqual(device.tenant, self.tenant)

    def test_reports_are_throttled_per_device(self):
        from unittest import mock

        from apps.agent.views import DeviceReportThrottle
        with mock.patch.object(DeviceReportThrottle, 'THROTTLE_RATES', {'agent_report': '2/hour'}):
            cache.clear()
            first, second = self.token()['token'], self.token()['token']
            self.assertEqual([self.report(first).status_code for _ in range(3)], [200, 200, 429])
            self.assertEqual(self.report(second).status_code, 200)


class RoleTests(AgentBase):
    def test_enroll_code_roles(self):
        for role, expected in (('admin', 201), ('engineer', 201), ('dpo', 403), ('auditor', 403), ('employee', 403)):
            resp = client_for(member(self.tenant, role)).post('/api/v1/agent/enroll-code', {}, format='json')
            self.assertEqual(resp.status_code, expected, role)

    def test_device_list_roles(self):
        self.token()
        for role, expected in (('admin', 200), ('engineer', 200), ('dpo', 200), ('auditor', 200), ('employee', 403)):
            resp = client_for(member(self.tenant, role)).get('/api/v1/devices')
            self.assertEqual(resp.status_code, expected, role)
        self.assertEqual(len(self.api.get('/api/v1/devices').json()), 1)

    def test_retire_roles_and_tenant_isolation(self):
        device_id = self.token()['device_id']
        for role in ('dpo', 'auditor', 'employee'):
            resp = client_for(member(self.tenant, role)).post(f'/api/v1/devices/{device_id}/retire')
            self.assertEqual(resp.status_code, 403, role)
        other = client_for(member(make_minimal_tenant(name='Other Org'), 'admin'))
        self.assertEqual(other.post(f'/api/v1/devices/{device_id}/retire').status_code, 404)
        self.assertEqual(other.get('/api/v1/devices').json(), [])
        engineer = client_for(member(self.tenant, 'engineer'))
        self.assertEqual(engineer.post(f'/api/v1/devices/{device_id}/retire').status_code, 200)
        self.assertEqual(engineer.post(f'/api/v1/devices/{device_id}/retire').status_code, 400)

    def test_device_list_shows_latest_results(self):
        self.report(self.token()['token'], firewall={'profiles': [{'name': 'Public', 'enabled': False}]})
        row = self.api.get('/api/v1/devices').json()[0]
        self.assertEqual(row['results']['T-DEV-FIREWALL'], 'fail')
        self.assertEqual(row['results']['T-DEV-DISK-ENC'], 'pass')


def device(**state):
    return SimpleNamespace(type='device', name='PC', state_json={'checks': state}, last_seen=timezone.now())


class DeviceCheckTests(Phase1Base):
    def test_unknown_check_gives_needs_evidence_never_fail(self):
        for fn in (devices.check_disk_encryption, devices.check_firewall, devices.check_antivirus,
                   devices.check_patch_age, devices.check_screen_lock):
            self.assertEqual(fn(None, device())[0], 'needs_evidence', fn.__name__)

    def test_firewall_needs_every_profile(self):
        on = {'profiles': [{'name': 'Domain', 'enabled': True}]}
        off = {'profiles': [{'name': 'Domain', 'enabled': True}, {'name': 'Public', 'enabled': False}]}
        self.assertEqual(devices.check_firewall(None, device(firewall=on))[0], 'pass')
        self.assertEqual(devices.check_firewall(None, device(firewall=off))[0], 'fail')

    def test_antivirus_signatures_must_be_fresh(self):
        old = (timezone.now() - timedelta(days=8)).isoformat()
        av = {'antivirus_enabled': True, 'realtime_enabled': True, 'signature_updated': old}
        self.assertEqual(devices.check_antivirus(None, device(antivirus=av))[0], 'fail')
        av['signature_updated'] = timezone.now().isoformat()
        self.assertEqual(devices.check_antivirus(None, device(antivirus=av))[0], 'pass')
        av['realtime_enabled'] = False
        self.assertEqual(devices.check_antivirus(None, device(antivirus=av))[0], 'fail')

    @override_settings(DEVICE_PATCH_MAX_DAYS=10)
    def test_patch_age_limit_is_configurable(self):
        day = (timezone.now() - timedelta(days=20)).date().isoformat()
        self.assertEqual(devices.check_patch_age(None, device(last_patch_date={'date': day}))[0], 'fail')
        with override_settings(DEVICE_PATCH_MAX_DAYS=30):
            self.assertEqual(devices.check_patch_age(None, device(last_patch_date={'date': day}))[0], 'pass')

    def test_screen_lock_at_most_900_seconds_and_secure(self):
        self.assertEqual(devices.check_screen_lock(None, device(screen_lock={'timeout_seconds': 900}))[0], 'pass')
        self.assertEqual(devices.check_screen_lock(None, device(screen_lock={'timeout_seconds': 1200}))[0], 'fail')
        self.assertEqual(devices.check_screen_lock(None, device(screen_lock={'timeout_seconds': 0}))[0], 'fail')
        insecure = {'timeout_seconds': 300, 'secure': False}
        self.assertEqual(devices.check_screen_lock(None, device(screen_lock=insecure))[0], 'fail')

    def test_stale_device_needs_evidence(self):
        d = device()
        self.assertEqual(devices.check_stale(None, d)[0], 'pass')
        d.last_seen = timezone.now() - timedelta(days=8)
        self.assertEqual(devices.check_stale(None, d)[0], 'needs_evidence')

    def test_legacy_sample_devices_still_work(self):
        legacy = SimpleNamespace(type='device', name='PC', state_json={'disk_encrypted': False, 'screen_lock': True})
        self.assertEqual(devices.check_disk_encryption(None, legacy)[0], 'fail')
        self.assertEqual(devices.check_screen_lock(None, legacy)[0], 'pass')


class WindowsDateTests(Phase1Base):
    def test_seven_digit_fractions_and_utc_suffix_are_read(self):
        value = devices._when('2026-12-16T20:21:10.1234567Z')
        self.assertEqual((value.year, value.second, value.microsecond), (2026, 10, 123456))
