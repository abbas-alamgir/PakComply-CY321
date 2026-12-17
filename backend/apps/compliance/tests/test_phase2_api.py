"""
Phase 2: rule engine, findings, recommendations, tasks, exceptions, evidence, documents.

"Done when" (BUILD_SPEC 15, Phase 2):
* a seeded demo organisation gets a ranked findings list with risk bands and recommendations;
* uploading evidence turns needs_evidence into pass;
* evidence cannot be changed or deleted.
(The risk unit tests are in test_risk.py.)
"""
import io
import shutil
import tempfile
import zipfile
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from apps.compliance.models import (
    Finding,
    Mismatch,
    PolicyAcceptance,
    Question,
    Task,
    TestDefinition,
    TestException,
    TestResult,
)
from apps.compliance.tests.test_phase1_api import Phase1Base, client_for
from apps.core.testing import make_member, make_minimal_tenant
from apps.evidence.models import Evidence

PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'
MEDIA = tempfile.mkdtemp(prefix='pakcomply-test-media-')


_seq = iter(range(1, 10_000))


def member(tenant, role):
    """A member with a unique email, so a test can add several people with the same role."""
    return make_member(tenant, role, email=f'{role}{next(_seq)}@phase2.test')


def pdf(name='proof.pdf', content=PDF):
    return SimpleUploadedFile(name, content, content_type='application/pdf')


def docx():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('word/document.xml', '<w:document/>')
    return SimpleUploadedFile('policy.docx', buf.getvalue())


@override_settings(MEDIA_ROOT=MEDIA)
class Phase2Base(Phase1Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def evaluate(self, aid, client=None):
        resp = (client or self.api).post(f'/api/v1/assessments/{aid}/evaluate')
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()

    def findings(self, aid, **params):
        return self.api.get(f'/api/v1/assessments/{aid}/findings', params).json()

    def finding(self, aid, rule_id):
        return Finding.objects.get(assessment_id=aid, requirement_id=rule_id)

    def auto_result(self, code, status, resource='user:ali', age_hours=0):
        return TestResult.objects.create(
            tenant=self.tenant, test=TestDefinition.objects.get(code=code), source='automatic',
            resource_id=resource, status=status, evaluated_at=timezone.now() - timedelta(hours=age_hours),
        )

    def upload(self, client=None, **fields):
        return (client or self.api).post('/api/v1/evidence', {'file': pdf(), **fields}, format='multipart')


class RuleEngineTests(Phase2Base):
    def test_demo_organisation_gets_ranked_findings_with_bands_and_recommendations(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        self.answer(aid, 'Q-BRE-01', 'partial')
        self.answer(aid, 'Q-GOV-03', 'yes')
        summary = self.evaluate(aid)

        data = self.findings(aid)
        self.assertGreater(len(data), 3)
        scores = [float(f['risk_score']) for f in data]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(f['risk_band'] in {'low', 'medium', 'high', 'critical'} for f in data))
        sec = next(f for f in data if f['requirement_id'] == 'R-9.2c')
        self.assertEqual(sec['status'], 'fail')
        self.assertEqual(sec['recommendation']['bill_reference'], 's.9(2)(c)')
        self.assertEqual(sec['recommendation']['priority'], 'p2')  # T2 * 3 = 6 -> medium
        self.assertNotIn('{', sec['recommendation']['text'])
        self.assertEqual(self.finding(aid, 'R-13.1').status, 'partial')
        self.assertGreaterEqual(summary['tasks_created'], 2)
        self.assertIsNotNone(summary['weighted_score'])

    def test_unanswered_requirement_needs_evidence_and_never_passes(self):
        aid = self.start()
        self.evaluate(aid)
        self.assertEqual(self.finding(aid, 'R-9.2c').status, 'needs_evidence')

    def test_controller_only_rules_are_not_evaluated_for_a_processor(self):
        self.put_scope(role='processor')
        aid = self.api.post('/api/v1/assessments').json()['id']
        self.evaluate(aid)
        ids = set(Finding.objects.filter(assessment_id=aid).values_list('requirement__applies_to', flat=True))
        self.assertNotIn('controller', ids)

    def test_commission_defined_rule_is_pending_never_fail(self):
        aid = self.start()
        q = Question.objects.filter(requirements='R-9.1', active=True).first()
        self.answer(aid, q.code, 'no')
        self.evaluate(aid)
        self.assertEqual(self.finding(aid, 'R-9.1').status, 'pending_commission')

    def test_current_automatic_result_overrides_a_better_answer_and_flags_a_mismatch(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-01', 'yes')
        self.auto_result('T-IDP-MFA-ALL', 'fail')
        summary = self.evaluate(aid)
        f = self.finding(aid, 'R-9.2c')
        self.assertEqual((f.status, f.mismatch, f.likelihood), ('fail', True, 3))
        self.assertEqual(summary['mismatches'], 1)
        m = Mismatch.objects.get(assessment_id=aid)
        self.assertEqual((m.claimed_value, m.observed_status), ('yes', 'fail'))
        self.assertEqual(len(self.api.get(f'/api/v1/assessments/{aid}/mismatches').json()), 1)

    def test_worse_answer_than_check_gets_a_note_not_a_mismatch(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-01', 'no')
        self.auto_result('T-IDP-MFA-ALL', 'pass')
        self.evaluate(aid)
        f = self.finding(aid, 'R-9.2c')
        self.assertFalse(f.mismatch)
        self.assertIn('confirm', f.rationale)

    def test_stale_automatic_result_is_ignored(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-01', 'no')
        self.auto_result('T-IDP-MFA-ALL', 'pass', age_hours=100)
        self.evaluate(aid)
        self.assertEqual(self.finding(aid, 'R-9.2c').status, 'fail')

    def test_active_exception_snoozes_a_failing_check(self):
        aid = self.start()
        self.auto_result('T-IDP-MFA-ALL', 'fail', resource='user:svc')
        dpo = member(self.tenant, 'dpo')
        TestException.objects.create(
            tenant=self.tenant, test=TestDefinition.objects.get(code='T-IDP-MFA-ALL'), resource_id='user:svc',
            reason='Service account with hardware key', requested_by=self.admin, approved_by=dpo,
            approved_at=timezone.now(), expires_at=timezone.now() + timedelta(days=30),
        )
        self.evaluate(aid)
        self.assertEqual(self.finding(aid, 'R-9.2c').status, 'needs_evidence')

    def test_re_evaluating_replaces_findings_and_keeps_one_open_task(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        self.evaluate(aid)
        self.evaluate(aid)
        self.assertEqual(Finding.objects.filter(assessment_id=aid, requirement_id='R-9.2c').count(), 1)
        self.assertEqual(Task.objects.filter(source_type='finding', source_id='R-9.2c').count(), 1)

    def test_completed_assessment_cannot_be_evaluated(self):
        aid = self.start()
        self.api.post(f'/api/v1/assessments/{aid}/complete')
        self.assertEqual(self.api.post(f'/api/v1/assessments/{aid}/evaluate').status_code, 409)

    def test_checklist_groups_controls_with_status(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        self.evaluate(aid)
        data = self.api.get('/api/v1/checklist').json()
        self.assertTrue(data['evaluated'])
        controls = [c for g in data['groups'] for c in g['controls']]
        self.assertTrue(any('R-9.2c' in c['requirement_ids'] and c['status'] == 'fail' for c in controls))
        self.assertTrue(any(c['open_tasks'] for c in controls))


class EvidenceTests(Phase2Base):
    def test_uploading_evidence_turns_needs_evidence_into_pass(self):
        aid = self.start()
        data = self.answer(aid, 'Q-SEC-01', 'yes').json()
        self.assertEqual(data['question']['answer']['result_status'], 'needs_evidence')
        self.evaluate(aid)
        self.assertEqual(self.finding(aid, 'R-9.2c').status, 'needs_evidence')

        resp = self.upload(assessment_id=aid, question_code='Q-SEC-01', title='MFA policy screenshot')
        self.assertEqual(resp.status_code, 201, resp.content)
        body = resp.json()
        self.assertEqual(len(body['hash']), 64)
        self.assertEqual(body['mime_type'], 'application/pdf')
        self.assertIsNotNone(body['retention_until'])

        questions = self.api.get(f'/api/v1/assessments/{aid}/questions').json()
        q = next(q for g in questions['groups'] for q in g['questions'] if q['code'] == 'Q-SEC-01')
        self.assertEqual(q['answer']['result_status'], 'pass')
        self.evaluate(aid)
        self.assertEqual(self.finding(aid, 'R-9.2c').status, 'pass')

    def test_evidence_cannot_be_changed_or_deleted(self):
        eid = self.upload().json()['id']
        for method in ('put', 'patch', 'delete'):
            self.assertEqual(getattr(self.api, method)(f'/api/v1/evidence/{eid}').status_code, 405, method)
        evidence = Evidence.objects.get(pk=eid)
        evidence.title = 'changed'
        with self.assertRaises(ValidationError):
            evidence.save()
        with self.assertRaises(ValidationError):
            evidence.delete()
        self.assertEqual(Evidence.objects.get(pk=eid).title, 'proof.pdf')

    def test_type_is_checked_from_the_content(self):
        resp = self.api.post('/api/v1/evidence', {'file': pdf('fake.pdf', b'MZ\x90\x00not a pdf')},
                             format='multipart')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('file', resp.json()['error']['fields'])
        self.assertEqual(self.api.post('/api/v1/evidence', {'file': docx()}, format='multipart').status_code, 201)

    def test_download_needs_a_fresh_link_for_the_same_user(self):
        eid = self.upload().json()['id']
        url = self.api.get(f'/api/v1/evidence/{eid}/download').json()['url']
        resp = self.api.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(b''.join(resp.streaming_content), PDF)
        self.assertEqual(self.api.get(url + 'x').status_code, 404)
        other = client_for(member(self.tenant, 'dpo'))
        self.assertEqual(other.get(url).status_code, 404)

    def test_answer_evidence_needs_an_answer_first(self):
        aid = self.start()
        resp = self.upload(assessment_id=aid, question_code='Q-SEC-01')
        self.assertEqual(resp.status_code, 400)

    def test_upload_roles(self):
        auditor = client_for(member(self.tenant, 'auditor'))
        self.assertEqual(self.upload(client=auditor).status_code, 403)
        self.assertEqual(self.upload(client=client_for(member(self.tenant, 'engineer'))).status_code, 201)
        employee = member(self.tenant, 'employee')
        emp = client_for(employee)
        self.assertEqual(self.upload(client=emp).status_code, 403)
        task = Task.objects.create(tenant=self.tenant, title='Upload training record', assignee=employee)
        self.assertEqual(self.upload(client=emp, task_id=str(task.pk)).status_code, 201)
        self.assertEqual(len(emp.get('/api/v1/evidence').json()), 1)  # only their task's evidence

    def test_other_tenants_evidence_is_invisible(self):
        eid = self.upload().json()['id']
        other = client_for(make_member(make_minimal_tenant(name='Other Org'), 'admin'))
        self.assertEqual(other.get('/api/v1/evidence').json(), [])
        self.assertEqual(other.get(f'/api/v1/evidence/{eid}/download').status_code, 404)


class TaskAndExceptionTests(Phase2Base):
    def setUp(self):
        super().setUp()
        self.employee = member(self.tenant, 'employee')
        self.task = Task.objects.create(tenant=self.tenant, title='Enable MFA', assignee=self.employee)
        self.other_task = Task.objects.create(tenant=self.tenant, title='Write policy')

    def test_employee_sees_and_moves_only_their_own_tasks(self):
        emp = client_for(self.employee)
        self.assertEqual([t['title'] for t in emp.get('/api/v1/tasks').json()], ['Enable MFA'])
        self.assertEqual(emp.patch(f'/api/v1/tasks/{self.task.pk}', {'status': 'done'}, format='json').status_code,
                         200)
        self.assertEqual(emp.patch(f'/api/v1/tasks/{self.task.pk}', {'title': 'x'}, format='json').status_code, 403)
        self.assertEqual(emp.patch(f'/api/v1/tasks/{self.other_task.pk}', {'status': 'done'},
                                   format='json').status_code, 404)
        self.assertEqual(emp.post('/api/v1/tasks', {'title': 'New'}, format='json').status_code, 403)

    def test_leads_create_and_assign_tasks(self):
        resp = self.api.post('/api/v1/tasks', {'title': 'Train staff', 'assignee': self.employee.pk}, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        outsider = make_member(make_minimal_tenant(name='Other Org'), 'admin')
        resp = self.api.post('/api/v1/tasks', {'title': 'x', 'assignee': outsider.pk}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_auditor_and_engineer_task_writes(self):
        auditor = client_for(member(self.tenant, 'auditor'))
        self.assertEqual(auditor.get('/api/v1/tasks').status_code, 200)
        self.assertEqual(auditor.patch(f'/api/v1/tasks/{self.task.pk}', {'status': 'done'},
                                       format='json').status_code, 403)
        engineer = client_for(member(self.tenant, 'engineer'))
        self.assertEqual(engineer.patch(f'/api/v1/tasks/{self.task.pk}', {'status': 'done'},
                                        format='json').status_code, 403)

    def request_exception(self, client=None, days=90):
        return (client or self.api).post('/api/v1/exceptions', {
            'test_code': 'T-IDP-MFA-ALL', 'resource_id': 'user:svc', 'reason': 'Hardware key in use',
            'expires_at': (timezone.now() + timedelta(days=days)).isoformat(),
        }, format='json')

    def test_accepting_a_risk_needs_an_exception_approved_by_someone_else(self):
        exc_id = self.request_exception().json()['id']
        url = f'/api/v1/tasks/{self.task.pk}'
        self.assertEqual(self.api.patch(url, {'status': 'accepted_risk', 'exception': exc_id},
                                        format='json').status_code, 400)  # not approved yet
        self.assertEqual(self.api.post(f'/api/v1/exceptions/{exc_id}/approve').status_code, 403)  # requester
        dpo = client_for(member(self.tenant, 'dpo'))
        self.assertEqual(dpo.post(f'/api/v1/exceptions/{exc_id}/approve').status_code, 200)
        resp = self.api.patch(url, {'status': 'accepted_risk', 'exception': exc_id}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_exception_rules(self):
        self.assertEqual(self.request_exception(days=400).status_code, 400)
        engineer = client_for(member(self.tenant, 'engineer'))
        exc_id = self.request_exception(client=engineer).json()['id']
        self.assertEqual(engineer.post(f'/api/v1/exceptions/{exc_id}/approve').status_code, 403)
        for role in ('employee', 'auditor'):
            self.assertEqual(self.request_exception(client=client_for(member(self.tenant, role))).status_code,
                             403, role)


class DocumentTests(Phase2Base):
    def create(self, client=None, **fields):
        return (client or self.api).post('/api/v1/documents', {
            'type': 'policy', 'title': 'Acceptable use policy', 'requires_acceptance': True, 'file': docx(),
            **fields}, format='multipart')

    def test_document_lifecycle_and_acceptance(self):
        resp = self.create()
        self.assertEqual(resp.status_code, 201, resp.content)
        doc = resp.json()
        self.assertEqual(len(doc['hash']), 64)
        employee = member(self.tenant, 'employee')
        emp = client_for(employee)
        self.assertEqual(emp.get('/api/v1/documents').json(), [])  # drafts are hidden from employees
        self.assertEqual(emp.post(f"/api/v1/documents/{doc['id']}/accept").status_code, 404)

        self.assertEqual(self.api.post(f"/api/v1/documents/{doc['id']}/approve").status_code, 200)
        self.assertEqual(self.api.patch(f"/api/v1/documents/{doc['id']}", {'title': 'x'},
                                        format='json').status_code, 400)  # approved: no edits
        resp = emp.post(f"/api/v1/documents/{doc['id']}/accept")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['accepted_by_me'])
        emp.post(f"/api/v1/documents/{doc['id']}/accept")
        acceptance = PolicyAcceptance.objects.get(document_id=doc['id'])
        with self.assertRaises(ValidationError):
            acceptance.delete()

    def test_document_roles(self):
        for role in ('engineer', 'employee', 'auditor'):
            self.assertEqual(self.create(client=client_for(member(self.tenant, role))).status_code, 403, role)
        doc_id = self.create().json()['id']
        auditor = client_for(member(self.tenant, 'auditor'))
        self.assertEqual(auditor.get('/api/v1/documents').status_code, 200)
        self.assertEqual(auditor.post(f'/api/v1/documents/{doc_id}/approve').status_code, 403)

    def test_bad_file_is_refused(self):
        resp = self.create(file=SimpleUploadedFile('x.docx', b'not a document'))
        self.assertEqual(resp.status_code, 400)


class Phase2RoleAndTenantTests(Phase2Base):
    def test_reading_findings_by_role(self):
        aid = self.start()
        self.evaluate(aid)
        for role, expected in (('dpo', 200), ('engineer', 200), ('auditor', 200), ('employee', 403)):
            client = client_for(member(self.tenant, role))
            self.assertEqual(client.get(f'/api/v1/assessments/{aid}/findings').status_code, expected, role)
            self.assertEqual(client.get('/api/v1/checklist').status_code, expected, role)

    def test_only_leads_evaluate(self):
        aid = self.start()
        for role in ('engineer', 'employee', 'auditor'):
            client = client_for(member(self.tenant, role))
            self.assertEqual(client.post(f'/api/v1/assessments/{aid}/evaluate').status_code, 403, role)
        self.evaluate(aid, client=client_for(member(self.tenant, 'dpo')))

    def test_other_organisations_results_return_404(self):
        aid = self.start()
        self.evaluate(aid)
        other = client_for(make_member(make_minimal_tenant(name='Other Org'), 'admin'))
        for path in ('findings', 'mismatches', 'recommendations'):
            self.assertEqual(other.get(f'/api/v1/assessments/{aid}/{path}').status_code, 404, path)
        self.assertEqual(other.post(f'/api/v1/assessments/{aid}/evaluate').status_code, 404)
        task = Task.objects.filter(tenant=self.tenant).first() or Task.objects.create(tenant=self.tenant, title='t')
        self.assertEqual(other.patch(f'/api/v1/tasks/{task.pk}', {'status': 'done'}, format='json').status_code, 404)
