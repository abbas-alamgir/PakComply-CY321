"""
Phase 4: deadline clocks, breach manager, DSR tracker, alerts.

"Done when" (BUILD_SPEC 15, Phase 4):
* frozen-time tests at 0%, 50%, 80% and over 100% raise exactly the expected alerts;
* a breach past 72 hours cannot be closed without a delay reason;
* the notification draft contains all 4 items of s.13(3).
"""
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from apps.compliance.models import TestResult
from apps.compliance.tests.test_phase1_api import Phase1Base, client_for
from apps.compliance.tests.test_phase2_api import member
from apps.core.testing import make_minimal_tenant
from apps.privacy_ops.clocks import check_clocks
from apps.privacy_ops.models import Alert, Breach, DataSubjectRequest

T0 = timezone.now().replace(microsecond=0) - timedelta(days=60)


def alert_labels(tenant, prefix):
    return sorted(k.rsplit(':', 1)[1] for k in Alert.objects.filter(tenant=tenant, dedupe_key__startswith=prefix)
                  .values_list('dedupe_key', flat=True))


class Base(Phase1Base):
    def breach(self, aware=None, **extra):
        aware = aware or timezone.now()
        body = {'detected_at': aware.isoformat(), 'aware_at': aware.isoformat(),
                'description': 'Misconfigured storage bucket exposed customer invoices.', **extra}
        resp = self.api.post('/api/v1/breaches', body, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()

    def request_(self, type_='access', received=None):
        body = {'type': type_}
        if received:
            body['received_at'] = received.isoformat()
        resp = self.api.post('/api/v1/requests', body, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()


class FrozenClockTests(Base):
    def test_breach_alerts_at_0_50_80_and_over_100_percent(self):
        b = Breach.objects.create(tenant=self.tenant, reference='BR-T-1', detected_at=T0, aware_at=T0,
                                  description='x')
        expected = [(0, []), (0.5, ['24h']), (0.8, ['24h', '48h']), (1.01, ['24h', '48h', '66h', '72h'])]
        for frac, labels in expected:
            check_clocks(self.tenant, now=T0 + timedelta(hours=72 * frac))
            self.assertEqual(alert_labels(self.tenant, f'breach:{b.pk}:'), sorted(labels), frac)
        # Each alert is raised once.
        before = Alert.objects.count()
        check_clocks(self.tenant, now=T0 + timedelta(hours=100))
        self.assertEqual(Alert.objects.count(), before)
        self.assertEqual(Alert.objects.get(dedupe_key=f'breach:{b.pk}:72h').severity, 'critical')

    def test_request_alerts_at_0_50_80_and_over_100_percent(self):
        for type_, days in (('access', 30), ('erasure', 14), ('object', 21)):
            r = DataSubjectRequest.objects.create(tenant=self.tenant, reference=f'DSR-{type_}', type=type_,
                                                  received_at=T0, due_at=T0 + timedelta(days=days))
            prefix = f'request:{r.pk}:'
            for frac, labels in [(0, []), (0.5, ['50%']), (0.8, ['50%', '80%']), (1.01, ['100%', '50%', '80%'])]:
                check_clocks(self.tenant, now=T0 + timedelta(days=days * frac))
                self.assertEqual(alert_labels(self.tenant, prefix), labels, (type_, frac))

    def test_closed_items_raise_nothing(self):
        Breach.objects.create(tenant=self.tenant, reference='BR-T-2', detected_at=T0, aware_at=T0, description='x',
                              commission_notified_at=T0 + timedelta(hours=10), status='notified')
        DataSubjectRequest.objects.create(tenant=self.tenant, reference='DSR-c', type='access', received_at=T0,
                                          due_at=T0 + timedelta(days=30), status='completed',
                                          closed_at=T0 + timedelta(days=3))
        check_clocks(self.tenant, now=T0 + timedelta(days=40))
        self.assertFalse(Alert.objects.exists())
        statuses = set(TestResult.objects.values_list('status', flat=True))
        self.assertEqual(statuses, {'pass'})

    def test_clock_test_results(self):
        late = Breach.objects.create(tenant=self.tenant, reference='BR-T-3', detected_at=T0, aware_at=T0,
                                     description='x')
        DataSubjectRequest.objects.create(tenant=self.tenant, reference='DSR-l', type='erasure', received_at=T0,
                                          due_at=T0 + timedelta(days=14))
        check_clocks(self.tenant, now=T0 + timedelta(days=20))
        self.assertEqual(TestResult.objects.get(test__code='T-CLK-BREACH-72', resource_id=str(late.pk)).status, 'fail')
        self.assertEqual(TestResult.objects.get(test__code='T-CLK-DSR-ERASE').status, 'fail')

    def test_extension_moves_the_clock(self):
        r = self.request_('access', received=timezone.now() - timedelta(days=20))
        resp = self.api.post(f"/api/v1/requests/{r['id']}/extend",
                             {'extension_reason': 'Data held in archived systems',
                              'commission_notified_at': timezone.now().isoformat()}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        self.assertEqual(body['status'], 'extended')
        self.assertLess(body['clock']['elapsed_pct'], 50)  # 20 of 44 days


class BreachTests(Base):
    def test_breach_past_72_hours_needs_delay_reason_to_close(self):
        b = self.breach(aware=timezone.now() - timedelta(hours=80))
        resp = self.api.patch(f"/api/v1/breaches/{b['id']}", {'status': 'closed'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('delay_reason', resp.json()['error']['fields'])
        resp = self.api.patch(f"/api/v1/breaches/{b['id']}",
                              {'status': 'closed', 'delay_reason': 'Forensic review needed first.'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['status'], 'closed')
        self.assertEqual(self.api.patch(f"/api/v1/breaches/{b['id']}", {'measures': 'x'},
                                        format='json').status_code, 400)

    def test_breach_notified_in_time_closes_without_reason(self):
        aware = timezone.now() - timedelta(hours=80)
        b = self.breach(aware=aware)
        resp = self.api.patch(f"/api/v1/breaches/{b['id']}",
                              {'commission_notified_at': (aware + timedelta(hours=30)).isoformat()}, format='json')
        self.assertEqual(resp.json()['status'], 'notified')
        resp = self.api.patch(f"/api/v1/breaches/{b['id']}", {'status': 'closed'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_notification_draft_has_the_four_items(self):
        dpo = member(self.tenant, 'dpo')
        b = self.breach(approx_subjects=1200, consequences='Customers may receive phishing emails.',
                        measures='Bucket made private; keys rotated.')
        draft = self.api.get(f"/api/v1/breaches/{b['id']}/notification-draft").json()
        self.assertEqual(set(draft['items']), {'nature', 'dpo_contact', 'consequences', 'measures'})
        for part in ('s.13(3)(a)', 's.13(3)(b)', 's.13(3)(c)', 's.13(3)(d)', '1200', dpo.email,
                     'phishing', 'keys rotated', 'Misconfigured storage bucket'):
            self.assertIn(part, draft['text'])
        approved = client_for(dpo).post(f"/api/v1/breaches/{b['id']}/notification-draft/approve").json()
        self.assertIsNotNone(approved['approved_at'])
        self.assertEqual(client_for(member(self.tenant, 'engineer')).post(
            f"/api/v1/breaches/{b['id']}/notification-draft/approve").status_code, 403)

    def test_description_must_not_contain_personal_data(self):
        for value in ('Leaked CNIC 35202-1234567-1', 'Sent to ali@example.com', 'Called 0300-1234567'):
            resp = self.api.post('/api/v1/breaches', {'detected_at': timezone.now().isoformat(),
                                                      'aware_at': timezone.now().isoformat(),
                                                      'description': value}, format='json')
            self.assertEqual(resp.status_code, 400, value)

    def test_references_are_sequential(self):
        self.assertEqual(self.breach()['reference'][-4:], '0001')
        self.assertEqual(self.breach()['reference'][-4:], '0002')


class RequestTests(Base):
    def test_due_dates_follow_the_type(self):
        for type_, days in (('access', 30), ('correction', 30), ('erasure', 14), ('object', 21)):
            r = self.request_(type_)
            due = DataSubjectRequest.objects.get(pk=r['id'])
            self.assertEqual(due.due_at - due.received_at, timedelta(days=days), type_)

    def test_extension_needs_reason_and_notice_and_only_for_access_or_correction(self):
        r = self.request_('access')
        self.assertEqual(self.api.post(f"/api/v1/requests/{r['id']}/extend", {}, format='json').status_code, 400)
        erase = self.request_('erasure')
        resp = self.api.post(f"/api/v1/requests/{erase['id']}/extend",
                             {'extension_reason': 'x', 'commission_notified_at': timezone.now().isoformat()},
                             format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.api.patch(f"/api/v1/requests/{r['id']}", {'status': 'extended'},
                                        format='json').status_code, 400)

    def test_refusal_needs_a_listed_ground_and_completion_needs_outcome(self):
        r = self.request_('access')
        url = f"/api/v1/requests/{r['id']}"
        self.assertEqual(self.api.patch(url, {'status': 'refused'}, format='json').status_code, 400)
        self.assertEqual(self.api.patch(url, {'status': 'refused', 'refusal_reason': 'because'},
                                        format='json').status_code, 400)
        self.assertEqual(self.api.patch(url, {'status': 'completed'}, format='json').status_code, 400)
        resp = self.api.patch(url, {'status': 'refused', 'refusal_reason': 'identity_not_verified'}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(resp.json()['closed_at'])
        self.assertEqual(self.api.patch(url, {'outcome': 'x'}, format='json').status_code, 400)


class RoleAndAlertTests(Base):
    def test_roles(self):
        b = self.breach()
        for role, read, write in (('dpo', 200, 201), ('engineer', 200, 403), ('auditor', 200, 403),
                                  ('employee', 403, 403)):
            api = client_for(member(self.tenant, role))
            self.assertEqual(api.get('/api/v1/breaches').status_code, read, role)
            self.assertEqual(api.get('/api/v1/requests').status_code, read, role)
            self.assertEqual(api.post('/api/v1/requests', {'type': 'access'}, format='json').status_code, write, role)
            if role != 'dpo':
                self.assertEqual(api.patch(f"/api/v1/breaches/{b['id']}", {'measures': 'x'},
                                           format='json').status_code, 403, role)

    def test_other_tenant_is_404_and_delete_is_405(self):
        b = self.breach()
        other = client_for(member(make_minimal_tenant(name='Other Co'), 'admin'))
        self.assertEqual(other.get(f"/api/v1/breaches/{b['id']}").status_code, 404)
        self.assertEqual(other.get(f"/api/v1/breaches/{b['id']}/notification-draft").status_code, 404)
        self.assertEqual(other.get('/api/v1/breaches').json(), [])
        self.assertEqual(self.api.delete(f"/api/v1/breaches/{b['id']}").status_code, 405)

    @override_settings(ALERT_EMAILS_ENABLED=True)
    def test_alerts_list_read_preferences_and_email(self):
        engineer = member(self.tenant, 'engineer')
        client_for(engineer).put('/api/v1/alerts/preferences', {'email_types': ['mismatch']}, format='json')
        self.breach(aware=timezone.now() - timedelta(hours=73))  # raises 4 clock alerts
        alerts = self.api.get('/api/v1/alerts').json()
        self.assertEqual(len(alerts), 4)
        self.assertTrue(all(not a['read'] for a in alerts))
        self.assertEqual(self.api.post(f"/api/v1/alerts/{alerts[0]['id']}/read").status_code, 204)
        self.assertEqual(sum(a['read'] for a in self.api.get('/api/v1/alerts').json()), 1)
        recipients = {r for m in mail.outbox for r in m.to}
        self.assertIn(self.admin.email, recipients)
        self.assertNotIn(engineer.email, recipients)  # opted out of clock emails
        auditor = client_for(member(self.tenant, 'auditor'))
        self.assertEqual(auditor.post(f"/api/v1/alerts/{alerts[0]['id']}/read").status_code, 403)
        self.assertEqual(auditor.put('/api/v1/alerts/preferences', {'email_types': []},
                                     format='json').status_code, 403)
        self.assertEqual(client_for(member(self.tenant, 'employee')).get('/api/v1/alerts').json(), [])

    def test_bad_preference_type_is_rejected(self):
        resp = self.api.put('/api/v1/alerts/preferences', {'email_types': ['nope']}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_management_command_runs(self):
        from io import StringIO

        from django.core.management import call_command
        out = StringIO()
        with mock.patch('apps.privacy_ops.clocks.timezone.now', return_value=timezone.now()):
            call_command('check_clocks', stdout=out)
        self.assertIn('alerts raised', out.getvalue())
