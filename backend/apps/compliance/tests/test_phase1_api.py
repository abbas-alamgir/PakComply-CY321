"""
Phase 1 API: scoping, applicable rules, rulebook and questionnaire.

"Done when" (BUILD_SPEC 15, Phase 1):
* answering the scoping questions as "processor, no children" hides the
  controller-only and child rules;
* answering the questionnaire produces TestResults;
plus the role matrix (12.3) with positive and negative cases, tenant
isolation and the audit log.
"""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.compliance.models import Answer, Assessment, Question, Requirement, TestResult
from apps.compliance.rulebook import load_rulebook
from apps.core.testing import make_member, make_minimal_tenant
from apps.tenancy.models import AuditLog

SCOPE = {
    'pakistan_presence': 'established',
    'personal_use_only': False,
    'role': 'controller',
    'handles_children': False,
    'handles_sensitive': False,
    'handles_critical': False,
    'sends_data_abroad': False,
    'uses_automated_decisions': False,
    'processes_biometric_data': False,
    'significant_flag': False,
    'approx_data_subjects': '1k-10k',
}


def client_for(user):
    client = APIClient()
    client.force_login(user)
    return client


class Phase1Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        load_rulebook()

    def setUp(self):
        cache.clear()
        self.tenant = make_minimal_tenant(name='Indus Logistics')
        self.admin = make_member(self.tenant, 'admin')
        self.api = client_for(self.admin)

    def put_scope(self, client=None, **overrides):
        return (client or self.api).put('/api/v1/org/scope', {**SCOPE, **overrides}, format='json')

    def start(self, client=None):
        self.put_scope()
        resp = (client or self.api).post('/api/v1/assessments')
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()['id']

    def answer(self, assessment_id, code, value, comment='', client=None):
        return (client or self.api).put(f'/api/v1/assessments/{assessment_id}/answers/{code}',
                                        {'value': value, 'comment': comment}, format='json')


class ScopingTests(Phase1Base):
    def test_processor_without_children_hides_controller_and_child_rules(self):
        self.assertEqual(self.put_scope(role='processor', handles_children=False).status_code, 200)
        data = self.api.get('/api/v1/org/applicable-rules').json()
        ids = {r['id'] for r in data['rules']}
        controller_only = set(Requirement.objects.filter(applies_to='controller').values_list('id', flat=True))
        child_rules = set(Requirement.objects.filter(area='children').values_list('id', flat=True))
        self.assertTrue(controller_only and child_rules)
        self.assertFalse(ids & controller_only)
        self.assertFalse(ids & child_rules)
        self.assertIn('R-9.4', ids)   # processor liability
        self.assertIn('R-13.5', ids)  # processor breach notice
        self.assertIn('R-9.2a', ids)  # applies to both
        self.assertEqual(data['applicable_count'], len(ids))

    def test_controller_with_children_sees_child_rules_but_not_processor_rules(self):
        self.put_scope(role='controller', handles_children=True)
        ids = {r['id'] for r in self.api.get('/api/v1/org/applicable-rules').json()['rules']}
        self.assertTrue({'R-14.1', 'R-14.2', 'R-14.5', 'R-6.1'} <= ids)
        self.assertNotIn('R-9.4', ids)
        self.assertNotIn('R-13.5', ids)

    def test_flags_switch_on_their_rule_groups(self):
        self.put_scope(role='both', handles_critical=True, sends_data_abroad=True,
                       uses_automated_decisions=True, significant_flag=True)
        ids = {r['id'] for r in self.api.get('/api/v1/org/applicable-rules').json()['rules']}
        self.assertTrue({'R-31.2', 'R-31.1', 'R-29.4', 'R-5.4', 'R-15.1', 'R-9.4'} <= ids)

    def test_household_use_is_out_of_scope(self):
        data = self.put_scope(personal_use_only=True).json()
        self.assertFalse(data['in_scope'])
        rules = self.api.get('/api/v1/org/applicable-rules').json()
        self.assertEqual((rules['applicable_count'], rules['out_of_scope_reason']), (0, 'personal_use_only'))

    def test_no_link_to_pakistan_is_out_of_scope(self):
        self.assertFalse(self.put_scope(pakistan_presence='none').json()['in_scope'])
        self.assertEqual(self.api.get('/api/v1/org/applicable-rules').json()['out_of_scope_reason'],
                         'no_pakistan_link')
        self.assertTrue(self.put_scope(pakistan_presence='foreign_targeting').json()['in_scope'])

    def test_in_scope_cannot_be_forced_by_the_client(self):
        data = self.put_scope(personal_use_only=True, in_scope=True).json()
        self.assertFalse(data['in_scope'])

    def test_scope_changes_are_audited_with_the_changed_flags(self):
        self.put_scope()
        self.put_scope(handles_children=True)
        entry = AuditLog.objects.filter(tenant=self.tenant, action='scope_updated').order_by('-at').first()
        self.assertEqual(entry.details['changes'], {'handles_children': [False, True]})
        self.assertIsNotNone(self.api.get('/api/v1/org/scope').json()['onboarded_at'])

    def test_invalid_scope_is_rejected_with_field_errors(self):
        resp = self.put_scope(role='overlord', approx_data_subjects='')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(set(resp.json()['error']['fields']), {'role', 'approx_data_subjects'})


class QuestionnaireTests(Phase1Base):
    def test_onboarding_is_required_before_an_assessment(self):
        resp = self.api.post('/api/v1/assessments')
        self.assertEqual((resp.status_code, resp.json()['error']['code']), (400, 'onboarding_required'))

    def test_only_one_assessment_in_progress(self):
        self.start()
        resp = self.api.post('/api/v1/assessments')
        self.assertEqual((resp.status_code, resp.json()['error']['code']), (409, 'assessment_in_progress'))

    def test_questions_follow_the_scope(self):
        aid = self.start()
        codes = {q['code'] for g in self.api.get(f'/api/v1/assessments/{aid}/questions').json()['groups']
                 for q in g['questions']}
        self.assertIn('Q-SEC-01', codes)
        self.assertNotIn('Q-CHI-01', codes)   # no children
        self.assertNotIn('Q-TRA-03', codes)   # no critical data
        self.assertNotIn('Q-VEN-04', codes)   # processor-only rule, tenant is a controller
        self.assertNotIn('Q-GOV-02', codes)   # not significant

        self.put_scope(handles_children=True, role='both')
        codes = {q['code'] for g in self.api.get(f'/api/v1/assessments/{aid}/questions').json()['groups']
                 for q in g['questions']}
        self.assertTrue({'Q-CHI-01', 'Q-VEN-04', 'Q-BRE-05'} <= codes)

    def test_answers_produce_test_results(self):
        aid = self.start()
        expected = {
            'Q-SEC-02': ('yes', 'pass'),         # no evidence required
            'Q-SEC-01': ('yes', 'needs_evidence'),  # evidence required, none attached
            'Q-SEC-04': ('partial', 'partial'),
            'Q-SEC-05': ('no', 'fail'),
            'Q-SEC-08': ('na', 'not_applicable'),
        }
        for code, (value, _) in expected.items():
            resp = self.answer(aid, code, value, comment='We have no servers.' if value == 'na' else '')
            self.assertEqual(resp.status_code, 200, resp.content)
        for code, (_, status) in expected.items():
            with self.subTest(code):
                result = TestResult.objects.get(assessment_id=aid, test__code=code)
                self.assertEqual((result.status, result.source), (status, 'questionnaire'))
                self.assertEqual(result.framework_version, '2023-draft.1')

    def test_changing_an_answer_updates_its_result(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-02', 'no')
        self.answer(aid, 'Q-SEC-02', 'yes')
        results = TestResult.objects.filter(assessment_id=aid, test__code='Q-SEC-02')
        self.assertEqual([r.status for r in results], ['pass'])

    def test_answer_response_has_the_result_and_progress(self):
        aid = self.start()
        data = self.answer(aid, 'Q-SEC-05', 'no').json()
        self.assertEqual(data['question']['answer']['result_status'], 'fail')
        self.assertEqual(data['progress']['answered'], 1)
        security = next(g for g in data['progress']['groups'] if g['group'] == 'security')
        self.assertEqual(security['answered'], 1)

    def test_not_applicable_needs_a_comment(self):
        aid = self.start()
        resp = self.answer(aid, 'Q-SEC-08', 'na')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('comment', resp.json()['error']['fields'])

    def test_invalid_value_is_rejected(self):
        aid = self.start()
        resp = self.answer(aid, 'Q-SEC-02', 'maybe')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('value', resp.json()['error']['fields'])

    def test_question_outside_the_scope_cannot_be_answered(self):
        aid = self.start()
        self.assertEqual(self.answer(aid, 'Q-CHI-01', 'yes').status_code, 404)
        self.assertEqual(self.answer(aid, 'Q-DOES-NOT-EXIST', 'yes').status_code, 404)

    def test_completed_assessment_is_frozen_and_the_next_copies_answers(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        self.assertEqual(self.api.post(f'/api/v1/assessments/{aid}/complete').status_code, 200)
        resp = self.answer(aid, 'Q-SEC-05', 'yes')
        self.assertEqual((resp.status_code, resp.json()['error']['code']), (409, 'assessment_completed'))

        second = self.api.post('/api/v1/assessments').json()['id']
        copied = Answer.objects.get(assessment_id=second, question_id='Q-SEC-05')
        self.assertEqual(copied.value, 'no')
        self.assertEqual(TestResult.objects.get(assessment_id=second, test__code='Q-SEC-05').status, 'fail')
        # The first assessment keeps its own answer.
        self.assertEqual(Answer.objects.get(assessment_id=aid, question_id='Q-SEC-05').value, 'no')

    def test_answers_and_assessments_are_audited(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        actions = set(AuditLog.objects.filter(tenant=self.tenant).values_list('action', flat=True))
        self.assertTrue({'assessment_started', 'answer_saved'} <= actions)

    def test_assessment_snapshot_records_the_scope(self):
        aid = self.start()
        assessment = Assessment.objects.get(pk=aid)
        self.assertEqual(assessment.scope_snapshot_json['role'], 'controller')
        self.assertEqual(assessment.framework_version, '2023-draft.1')


class RulebookApiTests(Phase1Base):
    def test_rulebook_has_definitions_and_drafting_notes(self):
        data = self.api.get('/api/v1/rulebook').json()
        self.assertEqual(data['version'], '2023-draft.1')
        self.assertEqual(len(data['definitions']), 10)
        self.assertEqual(len(data['drafting_notes']), 6)
        self.assertEqual(data['verified_count'], 0)

    def test_rules_list_filters_and_marks_applicability(self):
        self.put_scope()
        rules = self.api.get('/api/v1/rules?area=children').json()
        self.assertTrue(rules)
        self.assertTrue(all(r['area'] == 'children' and r['applicable'] is False for r in rules))
        applicable = self.api.get('/api/v1/rules?applicable=true').json()
        self.assertTrue(all(r['applicable'] for r in applicable))

    def test_rule_detail_links_questions_and_controls(self):
        rule = self.api.get('/api/v1/rules/R-9.2c').json()
        self.assertIn('Q-SEC-01', rule['question_codes'])
        self.assertIn('C-SEC-ACCESS', rule['control_codes'])
        self.assertFalse(rule['verified'])
        self.assertEqual(self.api.get('/api/v1/rules/R-404').status_code, 404)


class RoleMatrixTests(Phase1Base):
    """BUILD_SPEC 12.3: positive and negative cases for every Phase 1 endpoint."""

    def setUp(self):
        super().setUp()
        self.aid = self.start()
        self.clients = {role: client_for(make_member(self.tenant, role)) for role in
                        ('dpo', 'engineer', 'employee', 'auditor')}
        self.clients['admin'] = self.api

    def test_reading_compliance_data(self):
        urls = ['/api/v1/org/scope', '/api/v1/org/applicable-rules', '/api/v1/assessments',
                f'/api/v1/assessments/{self.aid}', f'/api/v1/assessments/{self.aid}/questions']
        expected = {'admin': 200, 'dpo': 200, 'engineer': 200, 'auditor': 200, 'employee': 403}
        for role, status in expected.items():
            for url in urls:
                with self.subTest(role=role, url=url):
                    self.assertEqual(self.clients[role].get(url).status_code, status)

    def test_rulebook_is_readable_by_every_member(self):
        for role, client in self.clients.items():
            for url in ('/api/v1/rulebook', '/api/v1/rules', '/api/v1/rules/R-7.1'):
                with self.subTest(role=role, url=url):
                    self.assertEqual(client.get(url).status_code, 200)

    def test_rulebook_is_read_only(self):
        for role, client in self.clients.items():
            with self.subTest(role=role):
                self.assertEqual(client.post('/api/v1/rules', {}, format='json').status_code, 403)

    def test_editing_scope_and_answers(self):
        expected = {'admin': 200, 'dpo': 200, 'engineer': 403, 'employee': 403, 'auditor': 403}
        for role, status in expected.items():
            client = self.clients[role]
            with self.subTest(role=role, action='scope'):
                self.assertEqual(self.put_scope(client=client).status_code, status)
            with self.subTest(role=role, action='answer'):
                self.assertEqual(self.answer(self.aid, 'Q-SEC-02', 'yes', client=client).status_code, status)

    def test_starting_and_completing_assessments(self):
        for role in ('engineer', 'employee', 'auditor'):
            with self.subTest(role=role):
                self.assertEqual(self.clients[role].post(f'/api/v1/assessments/{self.aid}/complete').status_code,
                                 403)
        self.assertEqual(self.clients['dpo'].post(f'/api/v1/assessments/{self.aid}/complete').status_code, 200)
        self.assertEqual(self.clients['auditor'].post('/api/v1/assessments').status_code, 403)
        self.assertEqual(self.clients['dpo'].post('/api/v1/assessments').status_code, 201)

    def test_auditor_gets_403_on_every_write(self):
        auditor = self.clients['auditor']
        writes = [
            ('put', '/api/v1/org/scope'), ('post', '/api/v1/assessments'),
            ('post', f'/api/v1/assessments/{self.aid}/complete'),
            ('put', f'/api/v1/assessments/{self.aid}/answers/Q-SEC-02'),
        ]
        for method, url in writes:
            with self.subTest(url=url):
                self.assertEqual(getattr(auditor, method)(url, {'value': 'yes'}, format='json').status_code, 403)


class IsolationTests(Phase1Base):
    def test_other_organisations_assessments_return_404(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        other = make_minimal_tenant(name='Beta Clinics')
        other_admin = client_for(make_member(other, 'admin'))
        for url in (f'/api/v1/assessments/{aid}', f'/api/v1/assessments/{aid}/questions'):
            with self.subTest(url=url):
                self.assertEqual(other_admin.get(url).status_code, 404)
        self.assertEqual(other_admin.post(f'/api/v1/assessments/{aid}/complete').status_code, 404)
        self.assertEqual(self.answer(aid, 'Q-SEC-05', 'yes', client=other_admin).status_code, 404)
        self.assertEqual(other_admin.get('/api/v1/assessments').json(), [])
        self.assertEqual(Answer.objects.get(assessment_id=aid, question_id='Q-SEC-05').value, 'no')

    def test_scope_is_per_organisation(self):
        self.put_scope(handles_children=True)
        other = make_minimal_tenant(name='Beta Clinics')
        other_admin = client_for(make_member(other, 'admin'))
        self.assertFalse(other_admin.get('/api/v1/org/scope').json()['handles_children'])


class QuestionModelTests(Phase1Base):
    def test_question_applies_only_when_a_linked_rule_applies(self):
        question = Question.objects.get(code='Q-VEN-04')  # R-9.4, processors only
        self.assertFalse(question.is_applicable_to_tenant(self.tenant))
        self.tenant.role = 'processor'
        self.assertTrue(question.is_applicable_to_tenant(self.tenant))
