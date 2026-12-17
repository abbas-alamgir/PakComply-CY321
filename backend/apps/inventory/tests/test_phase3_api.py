"""
Phase 3: inventory (ROPA), vendors, transfers, policy analyzer, data tests.

"Done when" (BUILD_SPEC 15, Phase 3):
* the fixture policy missing items (d) and (f) is reported exactly that way;
* a sensitive-data activity without explicit consent fails R-15.1;
* a vendor not named in the policy fails R-8.1;
* a made-up quote from the AI mode is dropped.
"""
import io
import json
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from apps.compliance.models import Finding, TestResult
from apps.compliance.tests.test_phase1_api import Phase1Base, client_for
from apps.compliance.tests.test_phase2_api import member
from apps.core.testing import make_minimal_tenant
from apps.inventory import policy_analyzer
from apps.inventory.keyword_rules import NOTICE_ITEMS
from apps.inventory.models import DataCategory, PolicyDocument, ProcessingActivity, Vendor

FIXTURES = Path(__file__).parent / 'fixtures'


def fixture(name):
    return (FIXTURES / name).read_text(encoding='utf-8')


class Phase3Base(Phase1Base):
    def add_policy(self, name, client=None):
        resp = (client or self.api).post('/api/v1/policies', {'source': 'paste', 'text': fixture(name)},
                                         format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()['id']

    def analyze(self, policy_id):
        resp = self.api.post(f'/api/v1/policies/{policy_id}/analyze')
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()

    def finding_status(self, assessment_id, rule):
        self.assertEqual(self.api.post(f'/api/v1/assessments/{assessment_id}/evaluate').status_code, 200)
        return Finding.objects.get(assessment_id=assessment_id, requirement_id=rule).status


class PolicyAnalyzerTests(Phase3Base):
    def test_missing_d_and_f_is_reported_exactly(self):
        result = self.analyze(self.add_policy('policy_missing_d_f.txt'))['result_json']
        self.assertEqual(result['missing'], ['cross_border_transfers', 'third_parties'])
        unclear = [k for k in NOTICE_ITEMS if result['items'][k]['status'] == 'unclear']
        self.assertEqual(unclear, [])

    def test_complete_policy_scores_full_and_passes_tests(self):
        analysis = self.analyze(self.add_policy('policy_complete.txt'))
        self.assertEqual(analysis['score'], 1.0)
        self.assertEqual(analysis['analyzer'], 'keyword')
        for code in ('T-POL-NOTICE-ITEMS', 'T-POL-LANGUAGE', 'T-POL-WITHDRAWAL', 'T-POL-GRIEVANCE'):
            self.assertEqual(TestResult.objects.filter(test__code=code).latest('evaluated_at').status, 'pass', code)

    def test_quotes_point_into_the_text(self):
        doc_id = self.add_policy('policy_complete.txt')
        text = PolicyDocument.objects.get(pk=doc_id).text
        for item in self.analyze(doc_id)['result_json']['items'].values():
            for q in item['quotes']:
                self.assertEqual(text[q['start']:q['end']], q['text'])

    def test_bilingual_policy_finds_urdu_items(self):
        result = self.analyze(self.add_policy('policy_bilingual.txt'))['result_json']
        self.assertEqual(result['missing'], [])
        self.assertTrue(result['languages']['urdu'] and result['languages']['english'])

    def test_versions_form_the_notice_register(self):
        self.add_policy('policy_missing_d_f.txt')
        self.add_policy('policy_complete.txt')
        versions = [d['version'] for d in self.api.get('/api/v1/policies').json()]
        self.assertEqual(versions, [2, 1])

    @override_settings(LLM_PROVIDER='anthropic')
    def test_made_up_ai_quote_is_dropped(self):
        doc_id = self.add_policy('policy_complete.txt')
        fake = {k: {'status': 'present', 'quotes': [{'text': 'We collect the following personal data'}],
                    'reason': 'ok'} for k in policy_analyzer.ALL_ITEMS}
        fake['third_parties']['quotes'] = [{'text': 'We sell your data to anyone who asks.'}]
        with mock.patch.object(policy_analyzer, 'llm_items', return_value=(fake, 'test-model')):
            analysis = self.analyze(doc_id)
        self.assertEqual(analysis['analyzer'], 'llm')
        self.assertEqual(analysis['result_json']['items']['third_parties']['quotes'], [])
        self.assertEqual(analysis['result_json']['dropped_quotes'], 1)
        self.assertEqual(len(analysis['result_json']['items']['data_collected']['quotes']), 1)

    @override_settings(LLM_PROVIDER='anthropic')
    def test_ai_failure_falls_back_to_keywords(self):
        doc_id = self.add_policy('policy_complete.txt')
        with mock.patch.object(policy_analyzer, 'llm_items', side_effect=RuntimeError('down')):
            analysis = self.analyze(doc_id)
        self.assertEqual(analysis['analyzer'], 'keyword')
        self.assertIn('failed', analysis['result_json']['note'])

    def test_private_url_is_refused(self):
        resp = self.api.post('/api/v1/policies', {'source': 'url', 'url': 'http://127.0.0.1/privacy'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_non_pdf_upload_is_refused(self):
        f = SimpleUploadedFile('p.pdf', b'MZ not a pdf', content_type='application/pdf')
        resp = self.api.post('/api/v1/policies', {'source': 'upload', 'file': f}, format='multipart')
        self.assertEqual(resp.status_code, 400)

    def test_docx_upload_is_read(self):
        import docx
        d = docx.Document()
        for line in fixture('policy_complete.txt').splitlines():
            d.add_paragraph(line)
        buf = io.BytesIO()
        d.save(buf)
        f = SimpleUploadedFile('notice.docx', buf.getvalue())
        resp = self.api.post('/api/v1/policies', {'source': 'upload', 'file': f}, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertIn('We collect the following', resp.json()['text'])


class DataTestRuleTests(Phase3Base):
    def test_sensitive_activity_without_explicit_consent_fails_r15_1(self):
        self.put_scope(handles_sensitive=True)
        aid = self.api.post('/api/v1/assessments').json()['id']
        cnic = DataCategory.objects.get(code='cnic', tenant__isnull=True)
        resp = self.api.post('/api/v1/activities', {
            'name': 'Customer KYC', 'purpose': 'Verify identity', 'legal_basis': 'consent',
            'categories': [str(cnic.pk)], 'explicit_consent_obtained': False}, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(self.finding_status(aid, 'R-15.1'), 'fail')
        # Recording explicit consent and a condition clears the data test.
        self.api.patch(f"/api/v1/activities/{resp.json()['id']}",
                       {'explicit_consent_obtained': True, 'sensitive_condition': 'employment_law'}, format='json')
        self.assertEqual(
            TestResult.objects.filter(test__code='T-INV-SENSITIVE').latest('evaluated_at').status, 'pass')

    def test_vendor_not_named_in_policy_fails_r8_1(self):
        aid = self.start()
        self.api.post('/api/v1/vendors', {'name': 'Zendesk', 'role': 'processor', 'country': 'us'}, format='json')
        self.api.post('/api/v1/vendors', {'name': 'Acme Payroll Services', 'role': 'processor'}, format='json')
        self.analyze(self.add_policy('policy_complete.txt'))
        listed = dict(Vendor.objects.values_list('name', 'listed_in_notice'))
        self.assertEqual(listed, {'Zendesk': True, 'Acme Payroll Services': False})
        self.assertEqual(self.finding_status(aid, 'R-8.1'), 'fail')

    def test_manual_override_is_kept(self):
        v = self.api.post('/api/v1/vendors', {'name': 'Acme Payroll Services', 'listed_in_notice': True},
                          format='json').json()
        self.assertEqual(v['listed_in_notice_source'], 'manual')
        self.analyze(self.add_policy('policy_complete.txt'))
        self.assertTrue(Vendor.objects.get(pk=v['id']).listed_in_notice)

    def test_transfer_without_basis_fails_and_deleted_record_stops_counting(self):
        act = self.api.post('/api/v1/activities', {'name': 'Support'}, format='json').json()
        t = self.api.post('/api/v1/transfers', {'activity': act['id'], 'destination_country': 'us'},
                          format='json').json()
        self.assertEqual(t['destination_country'], 'US')
        latest = TestResult.objects.filter(test__code='T-XB-BASIS', resource_id=t['id']).latest('evaluated_at')
        self.assertEqual(latest.status, 'fail')
        self.assertEqual(self.api.delete(f"/api/v1/transfers/{t['id']}").status_code, 204)
        latest = TestResult.objects.filter(test__code='T-XB-BASIS', resource_id=t['id']).latest('evaluated_at')
        self.assertEqual(latest.status, 'not_applicable')


class CsvTests(Phase3Base):
    def upload(self, body):
        f = SimpleUploadedFile('ropa.csv', body.encode('utf-8'), content_type='text/csv')
        return self.api.post('/api/v1/activities/import-csv', {'file': f}, format='multipart')

    def test_template_then_import_then_export_round_trip(self):
        template = self.api.get('/api/v1/activities/import-csv')
        self.assertEqual(template.status_code, 200)
        resp = self.upload(template.content.decode('utf-8'))
        self.assertEqual(resp.status_code, 201, resp.content)
        export = self.api.get('/api/v1/ropa/export').content.decode('utf-8')
        self.assertIn('Payroll', export)
        self.assertIn('contact_email', export)

    def test_bad_rows_are_reported_by_row_number_and_nothing_is_saved(self):
        body = ('name,legal_basis,categories,cross_border\n'
                'Good,consent,name,no\n'
                'Bad basis,guesswork,name,no\n'
                ',consent,nonsense,maybe\n')
        resp = self.upload(body)
        self.assertEqual(resp.status_code, 400)
        rows = {r['row']: r['errors'] for r in resp.json()['rows']}
        self.assertEqual(set(rows), {3, 4})
        self.assertIn('legal_basis', rows[3])
        self.assertEqual(set(rows[4]), {'name', 'categories', 'cross_border'})
        self.assertFalse(ProcessingActivity.objects.exists())

    def test_export_neutralises_formulas(self):
        self.api.post('/api/v1/activities', {'name': '=HYPERLINK("http://x")'}, format='json')
        self.assertIn('\'=HYPERLINK', self.api.get('/api/v1/ropa/export').content.decode('utf-8'))


class RoleAndTenantTests(Phase3Base):
    ENDPOINTS = ['/api/v1/activities', '/api/v1/vendors', '/api/v1/transfers', '/api/v1/data-stores',
                 '/api/v1/data-categories', '/api/v1/policies', '/api/v1/ropa/export']

    def test_readers_can_read_and_employees_cannot(self):
        for role, code in (('dpo', 200), ('engineer', 200), ('auditor', 200), ('employee', 403)):
            api = client_for(member(self.tenant, role))
            for url in self.ENDPOINTS:
                self.assertEqual(api.get(url).status_code, code, f'{role} {url}')

    def test_only_admin_and_dpo_write(self):
        self.assertEqual(client_for(member(self.tenant, 'dpo')).post(
            '/api/v1/vendors', {'name': 'A'}, format='json').status_code, 201)
        for role in ('engineer', 'employee', 'auditor'):
            api = client_for(member(self.tenant, role))
            self.assertEqual(api.post('/api/v1/vendors', {'name': 'B'}, format='json').status_code, 403, role)
            self.assertEqual(api.post('/api/v1/policies', {'source': 'paste', 'text': 'x'},
                                      format='json').status_code, 403, role)
        self.assertEqual(Vendor.objects.count(), 1)

    def test_other_tenant_records_are_404_and_cannot_be_linked(self):
        other = make_minimal_tenant(name='Other Co')
        other_api = client_for(member(other, 'admin'))
        v = other_api.post('/api/v1/vendors', {'name': 'Theirs'}, format='json').json()
        p = other_api.post('/api/v1/policies', {'source': 'paste', 'text': 'We collect data.'}, format='json').json()
        self.assertEqual(self.api.get(f"/api/v1/vendors/{v['id']}").status_code, 404)
        self.assertEqual(self.api.post(f"/api/v1/policies/{p['id']}/analyze").status_code, 404)
        resp = self.api.post('/api/v1/activities', {'name': 'X', 'vendors': [v['id']]}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.api.get('/api/v1/vendors').json(), [])

    def test_global_categories_are_read_only(self):
        cnic = DataCategory.objects.get(code='cnic', tenant__isnull=True)
        self.assertEqual(self.api.patch(f'/api/v1/data-categories/{cnic.pk}', {'name': 'x'},
                                        format='json').status_code, 404)
        resp = self.api.post('/api/v1/data-categories', {'code': 'cnic', 'name': 'Dup'}, format='json')
        self.assertEqual(resp.status_code, 400)
        resp = self.api.post('/api/v1/data-categories', {'code': 'loyalty', 'name': 'Loyalty points'}, format='json')
        self.assertEqual(resp.status_code, 201)


class KeywordUnitTests(Phase3Base):
    def test_fuzzy_vendor_match(self):
        found = policy_analyzer.named_vendors('We use Amazon Web Service and Zendsk.',
                                              ['Amazon Web Services', 'Zendesk', 'Oracle'])
        self.assertEqual(found, {'Amazon Web Services', 'Zendesk'})

    def test_verify_quotes_drops_unknown(self):
        items, dropped = policy_analyzer.verify_quotes('abc def', {'x': {'quotes': [{'text': 'def'}, {'text': 'zzz'}]}})
        self.assertEqual(dropped, 1)
        self.assertEqual(items['x']['quotes'], [{'text': 'def', 'start': 4, 'end': 7}])

    def test_llm_payload_is_json(self):
        self.assertIn('data_collected', policy_analyzer.LLM_PROMPT + ', '.join(policy_analyzer.ALL_ITEMS))
        json.dumps(policy_analyzer.keyword_items('We collect the following personal data.'))
