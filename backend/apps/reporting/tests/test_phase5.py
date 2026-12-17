"""
Phase 5: dashboard, PDF report, remaining alert sources and alert email.

"Done when" (BUILD_SPEC 15, Phase 5):
* the PDF for the demo organisation contains all 12 sections and the disclaimer on every page;
* the dashboard numbers match the findings list;
* an alert is emailed when SMTP is configured.
"""
import hashlib
import io
import re
import shutil
import tempfile
from collections import Counter
from datetime import timedelta

from django.core import mail
from django.test import override_settings
from django.utils import timezone
from pypdf import PdfReader

from apps.compliance.models import TestDefinition, TestResult
from apps.compliance.tests.test_phase1_api import client_for
from apps.compliance.tests.test_phase2_api import Phase2Base, member
from apps.core.testing import make_minimal_tenant
from apps.evidence.models import Evidence
from apps.integrations.models import Integration
from apps.inventory.models import Device
from apps.privacy_ops import system_alerts
from apps.privacy_ops.models import Alert
from apps.reporting.models import Report
from apps.reporting.pdf import T

MEDIA = tempfile.mkdtemp(prefix='pakcomply-test-reports-')
DISCLAIMER_START = 'Assessed against the 2023 draft'


def norm(text):
    return re.sub(r'\s+', ' ', text)


@override_settings(MEDIA_ROOT=MEDIA)
class Base(Phase2Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def demo(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        self.answer(aid, 'Q-BRE-01', 'partial')
        self.answer(aid, 'Q-GOV-03', 'yes')
        self.upload(title='MFA policy')
        self.api.post('/api/v1/activities', {'name': 'Payroll', 'legal_basis': 'contract'}, format='json')
        self.api.post('/api/v1/requests', {'type': 'access'}, format='json')
        self.evaluate(aid)
        return aid

    def report(self, aid, language='en', client=None):
        resp = (client or self.api).post(f'/api/v1/assessments/{aid}/report', {'language': language}, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()


class ReportTests(Base):
    def test_demo_pdf_has_12_sections_and_disclaimer_on_every_page(self):
        rep = self.report(self.demo())
        self.assertEqual(rep['status'], 'ready', rep)
        resp = self.api.get(f"/api/v1/reports/{rep['id']}/download")
        self.assertEqual(resp.status_code, 200)
        data = b''.join(resp.streaming_content)
        self.assertEqual(hashlib.sha256(data).hexdigest(), rep['sha256'])
        pages = [norm(p.extract_text()) for p in PdfReader(io.BytesIO(data)).pages]
        self.assertEqual(len(pages), rep['page_count'])
        self.assertGreater(len(pages), 2)
        for i, page in enumerate(pages, 1):
            self.assertIn(DISCLAIMER_START, page, f'page {i}')
        text = ' '.join(pages)
        for n, title in enumerate(T['en']['sections'], 1):
            self.assertIn(f'{n}. {title}', text)
        self.assertIn('R-9.2c', text)
        self.assertIn('Indus Logistics', text)

    def test_urdu_report_is_generated(self):
        rep = self.report(self.demo(), language='ur')
        self.assertEqual(rep['status'], 'ready', rep)
        report = Report.objects.get(pk=rep['id'])
        reader = PdfReader(report.file.open('rb'))
        self.assertEqual(len(reader.pages), rep['page_count'])
        fonts = {str(f) for p in reader.pages for f in (p['/Resources'].get('/Font') or {}).values()}
        self.assertTrue(fonts)

    def test_roles_and_tenancy(self):
        aid = self.demo()
        rep = self.report(aid)
        for role, code in (('engineer', 403), ('auditor', 403), ('employee', 403)):
            api = client_for(member(self.tenant, role))
            self.assertEqual(api.post(f'/api/v1/assessments/{aid}/report', {}, format='json').status_code, code, role)
        for role, code in (('engineer', 200), ('auditor', 200), ('employee', 403)):
            api = client_for(member(self.tenant, role))
            self.assertEqual(api.get('/api/v1/reports').status_code, code, role)
            self.assertEqual(api.get(f"/api/v1/reports/{rep['id']}/download").status_code, code, role)
        other = client_for(member(make_minimal_tenant(name='Other Co'), 'admin'))
        self.assertEqual(other.get(f"/api/v1/reports/{rep['id']}/download").status_code, 404)
        self.assertEqual(other.post(f'/api/v1/assessments/{aid}/report', {}, format='json').status_code, 404)
        self.assertEqual(other.get('/api/v1/reports').json(), [])


class DashboardTests(Base):
    def test_dashboard_numbers_match_the_findings_list(self):
        aid = self.demo()
        dash = self.api.get('/api/v1/dashboard').json()
        all_findings = self.findings(aid, all='true')
        open_findings = self.findings(aid)
        self.assertEqual(dash['assessment_id'], aid)
        self.assertEqual(dash['status_counts'], dict(Counter(f['status'] for f in all_findings)))
        self.assertEqual(dash['open_findings'], len(open_findings))
        self.assertEqual([r['requirement_id'] for r in dash['top_risks']],
                         [f['requirement_id'] for f in open_findings[:10]])
        chapter_total = sum(sum(c['counts'].values()) for c in dash['by_chapter'])
        self.assertEqual(chapter_total, len(all_findings))
        mismatches = self.api.get(f'/api/v1/assessments/{aid}/mismatches').json()
        self.assertEqual(dash['mismatch_count'], len(mismatches))
        self.assertEqual(len(dash['open_requests']), 1)
        self.assertEqual(len(dash['trend']), 1)
        self.assertIn('draft', dash['disclaimer'])

    def test_dashboard_roles(self):
        self.assertEqual(client_for(member(self.tenant, 'auditor')).get('/api/v1/dashboard').status_code, 200)
        self.assertEqual(client_for(member(self.tenant, 'employee')).get('/api/v1/dashboard').status_code, 403)
        self.assertIsNone(self.api.get('/api/v1/dashboard').json()['assessment_id'])


class AlertSourceTests(Base):
    def test_pass_to_fail_stale_device_connector_error_and_expiring_evidence(self):
        test = TestDefinition.objects.get(code='T-IDP-MFA-ALL')
        now = timezone.now()
        TestResult.objects.create(tenant=self.tenant, test=test, source='automatic', resource_id='user:ali',
                                  status='pass', evaluated_at=now - timedelta(hours=2))
        TestResult.objects.create(tenant=self.tenant, test=test, source='automatic', resource_id='user:ali',
                                  status='fail', evaluated_at=now - timedelta(hours=1))
        TestResult.objects.create(tenant=self.tenant, test=test, source='automatic', resource_id='user:sara',
                                  status='fail', evaluated_at=now)  # never passed: no alert
        Device.objects.create(tenant=self.tenant, hostname='LAPTOP-1', os='Windows', os_version='11',
                              agent_last_check=now - timedelta(days=20))
        Integration.objects.create(tenant=self.tenant, type=Integration._meta.get_field('type').choices[0][0],
                                   status='error', last_error='401 Unauthorized')
        # Evidence is write-once (and append-only in PostgreSQL), so it is created already near its expiry.
        Evidence.objects.create(tenant=self.tenant, source='upload', file_name='old-contract.pdf',
                                hash='a' * 64, retention_until=now + timedelta(days=10))
        self.assertEqual(system_alerts.scan(self.tenant, now), 4)
        self.assertEqual(system_alerts.scan(self.tenant, now), 0)  # raised once
        self.assertEqual(set(Alert.objects.values_list('type', flat=True)),
                         {'check_failed', 'device_stale', 'connector_error', 'evidence_expiring'})

    def test_new_mismatch_raises_an_alert_once(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-01', 'yes')
        self.auto_result('T-IDP-MFA-ALL', 'fail')
        self.evaluate(aid)
        self.assertEqual(Alert.objects.filter(type='mismatch').count(), 1)
        self.evaluate(aid)  # the same mismatch again: no new alert
        self.assertEqual(Alert.objects.filter(type='mismatch').count(), 1)

    @override_settings(ALERT_EMAILS_ENABLED=True)
    def test_alert_is_emailed_when_smtp_is_configured(self):
        Integration.objects.create(tenant=self.tenant, type=Integration._meta.get_field('type').choices[0][0],
                                   status='error', last_error='timeout')
        system_alerts.scan(self.tenant)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('connector error', mail.outbox[0].subject)
        self.assertIn(self.admin.email, mail.outbox[0].to)

    def test_no_email_without_smtp(self):
        Integration.objects.create(tenant=self.tenant, type=Integration._meta.get_field('type').choices[0][0],
                                   status='error')
        with override_settings(ALERT_EMAILS_ENABLED=False):
            system_alerts.scan(self.tenant)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(Alert.objects.count(), 1)
