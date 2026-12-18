"""
Phase 6: the website scanner. No network: httpx.MockTransport serves the pages
and the public-address check is patched only where a test needs a fake host.

"Done when" (BUILD_SPEC 15, Phase 6): scanning an HTTP-only test page fails R-9.2d.
"""
from unittest import mock

import httpx

from apps.compliance.models import Finding, Mismatch, TestResult
from apps.compliance.tests.test_phase1_api import Phase1Base, client_for
from apps.compliance.tests.test_phase2_api import member
from apps.core.testing import make_minimal_tenant
from apps.website import scanner, trackers
from apps.website.models import WebsiteScan

GOOD_HTML = """<html><head><script src="https://consent.cookiebot.com/uc.js"></script></head><body>
<form><input type="checkbox" name="newsletter"> Send me marketing email</form>
<a href="/privacy-policy">Privacy policy</a> <a href="mailto:dpo@example.pk">Contact us</a></body></html>"""
BAD_HTML = """<html><body><h1>Shop</h1>
<form><input type="checkbox" id="m" checked><label for="m">I agree to receive marketing offers</label></form>
</body></html>"""


def transport(html=GOOD_HTML, https=True, hsts=True, robots=''):
    def handler(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(200, text=robots) if robots else httpx.Response(404)
        if request.url.scheme == 'https':
            if not https:
                raise httpx.ConnectError('connection refused', request=request)
            headers = {'Strict-Transport-Security': 'max-age=31536000'} if hsts else {}
            return httpx.Response(200, text=html, headers=headers)
        if https:
            return httpx.Response(301, headers={'Location': str(request.url.copy_with(scheme='https'))})
        return httpx.Response(200, text=html)
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def run(html=GOOD_HTML, trackers_seen=(), **kw):
    with mock.patch.object(scanner, '_check_public_host'):
        return scanner.scan('https://shop.example.pk/', client=transport(html, **kw),
                            tracker_loader=lambda url: list(trackers_seen))


class ScannerTests(Phase1Base):
    def test_good_site_passes_every_check(self):
        result = run()
        self.assertEqual({c: r['status'] for c, r in result['checks'].items()}, dict.fromkeys(scanner.CODES, 'pass'))
        self.assertEqual(result['policy_url'], 'https://shop.example.pk/privacy-policy')

    def test_http_only_site_fails_https(self):
        self.assertEqual(run(https=False)['checks']['T-WEB-HTTPS']['status'], 'fail')

    def test_missing_hsts_is_partial(self):
        self.assertEqual(run(hsts=False)['checks']['T-WEB-HTTPS']['status'], 'partial')

    def test_bad_site_fails_policy_banner_preticked_contact(self):
        checks = run(BAD_HTML)['checks']
        for code in ('T-WEB-POLICY-LINK', 'T-WEB-CONSENT-BANNER', 'T-WEB-PRETICKED', 'T-WEB-CONTACT'):
            self.assertEqual(checks[code]['status'], 'fail', code)

    def test_urdu_policy_link_is_found(self):
        html = '<a href="/p">رازداری کی پالیسی</a>'
        self.assertEqual(run(html)['checks']['T-WEB-POLICY-LINK']['status'], 'pass')

    def test_trackers_before_consent_fail_and_note_children(self):
        seen = ['https://www.google-analytics.com/g/collect', 'https://connect.facebook.net/en_US/fbevents.js',
                'https://shop.example.pk/app.js']
        with mock.patch.object(scanner, '_check_public_host'):
            result = scanner.scan('https://shop.example.pk/', child_directed=True, client=transport(),
                                  tracker_loader=lambda url: seen)
        check = result['checks']['T-WEB-TRACKERS-PRECONSENT']
        self.assertEqual(check['status'], 'fail')
        self.assertEqual({t['category'] for t in check['trackers']}, {'analytics', 'social'})
        self.assertIn('R-14.5', check['message'])

    def test_without_playwright_trackers_need_evidence(self):
        with mock.patch.object(scanner, '_check_public_host'):
            result = scanner.scan('https://shop.example.pk/', client=transport(), tracker_loader=lambda url: None)
        self.assertEqual(result['checks']['T-WEB-TRACKERS-PRECONSENT']['status'], 'needs_evidence')

    def test_robots_txt_is_respected(self):
        result = run(robots='User-agent: *\nDisallow: /\n')
        self.assertTrue(all(r['status'] == 'needs_evidence' for r in result['checks'].values()))

    def test_private_addresses_are_refused(self):
        for url in ('http://127.0.0.1/', 'http://10.0.0.5/', 'http://169.254.169.254/latest/meta-data/'):
            with self.assertRaises(scanner.ScanError, msg=url):
                scanner.scan(url, client=transport(), tracker_loader=lambda u: [])

    def test_tracker_classification(self):
        self.assertEqual(trackers.classify('https://stats.g.doubleclick.net/x'), 'advertising')
        self.assertIsNone(trackers.classify('https://notdoubleclick.net/x'))


class ScanApiTests(Phase1Base):
    def scan(self, client=None, **kw):
        real = scanner.scan

        def fake(url, **options):
            with mock.patch.object(scanner, '_check_public_host'):
                return real(url, client=transport(**kw), tracker_loader=lambda u: [], **options)

        with mock.patch.object(scanner, 'scan', side_effect=fake), \
                mock.patch('apps.website.views.send_policy_to_analyzer', return_value='analysed'):
            return (client or self.api).post('/api/v1/website/scan', {'urls': ['shop.example.pk']}, format='json')

    def test_http_only_page_fails_r_9_2d_and_contradicts_a_yes(self):
        aid = self.start()
        self.answer(aid, 'Q-SEC-13', 'yes')
        resp = self.scan(https=False)
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.json()['status'], 'done')
        self.assertEqual(TestResult.objects.filter(test__code='T-WEB-HTTPS').latest('evaluated_at').status, 'fail')
        self.assertEqual(Finding.objects.get(assessment_id=aid, requirement_id='R-9.2d').status, 'fail')
        self.assertTrue(Mismatch.objects.filter(assessment_id=aid, question__code='Q-SEC-13').exists())

    def test_https_site_passes_r_9_2d(self):
        aid = self.start()
        self.scan()
        self.assertEqual(Finding.objects.get(assessment_id=aid, requirement_id='R-9.2d').status, 'pass')

    def test_unreachable_site_marks_the_scan_failed(self):
        with mock.patch.object(scanner, 'scan', side_effect=scanner.ScanError('nope')):
            resp = self.api.post('/api/v1/website/scan', {'urls': ['https://x.example.pk']}, format='json')
        self.assertEqual(resp.json()['status'], 'failed')

    def test_roles_and_tenant_isolation(self):
        for role, expected in (('dpo', 201), ('engineer', 201), ('auditor', 403), ('employee', 403)):
            self.assertEqual(self.scan(client_for(member(self.tenant, role))).status_code, expected, role)
        scan_id = WebsiteScan.objects.filter(tenant=self.tenant).first().pk
        for role, expected in (('auditor', 200), ('employee', 403)):
            c = client_for(member(self.tenant, role))
            self.assertEqual(c.get(f'/api/v1/website/scans/{scan_id}').status_code, expected, role)
            self.assertEqual(c.get('/api/v1/website/scans').status_code, expected, role)
        other = client_for(member(make_minimal_tenant(name='Other Org'), 'admin'))
        self.assertEqual(other.get(f'/api/v1/website/scans/{scan_id}').status_code, 404)
        self.assertEqual(other.get('/api/v1/website/scans').json(), [])

    def test_too_many_urls_rejected(self):
        resp = self.api.post('/api/v1/website/scan', {'urls': [f'https://a{i}.pk' for i in range(6)]}, format='json')
        self.assertEqual(resp.status_code, 400)


class PolicyHandoffTests(Phase1Base):
    def test_found_policy_is_analysed_once_per_text(self):
        from apps.inventory.models import PolicyAnalysis, PolicyDocument
        from apps.website.views import send_policy_to_analyzer

        text = 'We collect your name and email to deliver orders. Contact our grievance officer at dpo@example.pk.'
        with mock.patch('apps.inventory.policy_analyzer.text_from_url', return_value=text):
            first = send_policy_to_analyzer(self.tenant.pk, self.admin, 'https://shop.example.pk/privacy')
            second = send_policy_to_analyzer(self.tenant.pk, self.admin, 'https://shop.example.pk/privacy')
        self.assertIn('analysed', first)
        self.assertIn('unchanged', second)
        doc = PolicyDocument.objects.get(tenant=self.tenant)
        self.assertEqual(doc.source, 'url')
        self.assertTrue(PolicyAnalysis.objects.filter(policy_document=doc).exists())
