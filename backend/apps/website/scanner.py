"""
Website scanner (BUILD_SPEC 8.6, feature P5). Read-only and metadata only.

For one URL it checks HTTPS (redirect, valid certificate, HSTS), a privacy
policy link, a consent banner, trackers loaded before consent (only when
Playwright is installed, otherwise ``needs_evidence``), pre-ticked consent
boxes and a contact or grievance link. It respects ``robots.txt``, fetches
only the given page (the policy page is fetched by the analyzer), and applies
the policy analyzer's SSRF guard to every request, redirects included.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from apps.inventory.policy_analyzer import AnalyzerError, _check_public_host

from .cmp_signatures import BANNER_KEYWORDS, CMP_SCRIPTS
from .trackers import classify

USER_AGENT = 'PakComply-WebsiteScanner'
TIMEOUT = 15
MAX_REDIRECTS = 3
MAX_HTML = 2_000_000
TRACKER_WAIT_MS = 5000
POLICY_WORDS = ('privacy', 'رازداری')
CONTACT_WORDS = ('contact', 'grievance', 'complaint', 'رابطہ', 'شکایت')
CONSENT_WORDS = re.compile(r'consent|agree|marketing|newsletter|رضامندی|متفق', re.I)
CODES = ('T-WEB-HTTPS', 'T-WEB-POLICY-LINK', 'T-WEB-CONSENT-BANNER', 'T-WEB-TRACKERS-PRECONSENT',
         'T-WEB-PRETICKED', 'T-WEB-CONTACT')


class ScanError(ValueError):
    """The URL cannot be scanned (bad URL, private address, unreachable)."""


@dataclass
class Fetched:
    url: str
    status: int
    headers: dict
    text: str
    redirects: list[str] = field(default_factory=list)


def normalise(url: str) -> str:
    url = url.strip()
    if '://' not in url:
        url = 'https://' + url
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ScanError('Enter a web address that starts with http:// or https://.')
    return url


def fetch(client, url: str) -> Fetched:
    """GET with manual redirects, so every hop passes the public-address check."""
    hops: list[str] = []
    for _ in range(MAX_REDIRECTS + 1):
        try:
            _check_public_host(url)
        except AnalyzerError as exc:
            raise ScanError(str(exc)) from exc
        resp = client.get(url, headers={'User-Agent': USER_AGENT})
        if resp.is_redirect:
            hops.append(url)
            url = urljoin(url, resp.headers.get('location', ''))
            continue
        return Fetched(str(resp.url), resp.status_code, {k.lower(): v for k, v in resp.headers.items()},
                       resp.text[:MAX_HTML], hops)
    raise ScanError('Too many redirects.')


def robots_allows(client, url: str) -> bool:
    parsed = urlparse(url)
    try:
        resp = fetch(client, f'{parsed.scheme}://{parsed.netloc}/robots.txt')
    except Exception:  # no robots.txt (or unreachable): allowed
        return True
    if resp.status != 200:
        return True
    parser = RobotFileParser()
    parser.parse(resp.text.splitlines())
    return parser.can_fetch(USER_AGENT, url)


def check_https(client, url: str) -> tuple[dict, Fetched | None]:
    """HTTP redirects to HTTPS, the certificate is valid and HSTS is sent (R-9.2d)."""
    import httpx

    parsed = urlparse(url)
    http_url = parsed._replace(scheme='http').geturl()
    https_url = parsed._replace(scheme='https').geturl()
    problems: list[str] = []
    page = None
    try:
        page = fetch(client, https_url)
    except httpx.HTTPError as exc:
        problems.append('HTTPS does not work or the certificate is not valid'
                        + (f' ({type(exc).__name__})' if exc else ''))
    if page is not None and urlparse(page.url).scheme != 'https':
        problems.append('the HTTPS address redirects back to plain HTTP')
    try:
        plain = fetch(client, http_url)
        if urlparse(plain.url).scheme != 'https':
            problems.append('plain HTTP is served without a redirect to HTTPS')
        if page is None:
            page = plain
    except httpx.HTTPError:
        pass  # nothing on port 80 is fine
    hsts = bool(page and urlparse(page.url).scheme == 'https' and 'strict-transport-security' in page.headers)
    if page is not None and not problems and not hsts:
        return {'status': 'partial', 'message': 'HTTPS works, but no HSTS header is sent.', 'hsts': False}, page
    if problems:
        return {'status': 'fail', 'message': 'HTTPS problems: ' + '; '.join(problems) + '.', 'hsts': hsts}, page
    return {'status': 'pass', 'message': 'HTTP redirects to HTTPS, the certificate is valid and HSTS is sent.',
            'hsts': True}, page


def _links(soup, base: str) -> list[tuple[str, str]]:
    return [(a.get_text(' ', strip=True).lower(), urljoin(base, a['href'])) for a in soup.find_all('a', href=True)]


def check_policy_link(soup, base: str) -> dict:
    for text, href in _links(soup, base):
        if any(w in text or w in href.lower() for w in POLICY_WORDS):
            return {'status': 'pass', 'message': 'A privacy policy link was found.', 'policy_url': href}
    return {'status': 'fail', 'message': 'No privacy policy link was found on the page.'}


def check_banner(soup, html: str) -> dict:
    scripts = ' '.join((s.get('src') or '') + ' ' + (s.string or '')[:2000] for s in soup.find_all('script')).lower()
    cmp = next((c for c in CMP_SCRIPTS if c in scripts), None)
    if cmp:
        return {'status': 'pass', 'message': f'A consent-management platform was found ({cmp}).', 'cmp': cmp}
    text = soup.get_text(' ', strip=True).lower()
    word = next((k for k in BANNER_KEYWORDS if k in text), None)
    if word:
        return {'status': 'pass', 'message': f'Consent banner wording was found ("{word}").'}
    return {'status': 'fail', 'message': 'No consent banner or consent-management script was found.'}


def check_preticked(soup) -> dict:
    found = []
    for box in soup.select('input[type=checkbox][checked]'):
        context = ' '.join(filter(None, [box.get('name', ''), box.get('id', ''), box.get('aria-label', ''),
                                         box.parent.get_text(' ', strip=True) if box.parent else '']))
        if box.get('id'):
            label = soup.find('label', attrs={'for': box['id']})
            context += ' ' + (label.get_text(' ', strip=True) if label else '')
        if CONSENT_WORDS.search(context):
            found.append(context.strip()[:120])
    if found:
        return {'status': 'fail', 'message': f'{len(found)} consent checkbox(es) are ticked by default.',
                'examples': found[:5]}
    return {'status': 'pass', 'message': 'No consent checkbox is ticked by default.'}


def check_contact(soup, base: str) -> dict:
    for text, href in _links(soup, base):
        if href.lower().startswith('mailto:') or any(w in text or w in href.lower() for w in CONTACT_WORDS):
            return {'status': 'pass', 'message': 'A contact or grievance link was found.', 'contact_url': href}
    return {'status': 'fail', 'message': 'No contact or grievance link was found.'}


def playwright_requests(url: str) -> list[str] | None:
    """URLs requested in the first 5 seconds without any click, or None when Playwright is not installed."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    requested: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(user_agent=USER_AGENT)

            def guard(route):
                try:
                    _check_public_host(route.request.url)
                except AnalyzerError:
                    return route.abort()
                return route.continue_()

            page.route('**/*', guard)
            page.on('request', lambda r: requested.append(r.url))
            page.goto(url, wait_until='load', timeout=TIMEOUT * 1000)
            page.wait_for_timeout(TRACKER_WAIT_MS)
        finally:
            browser.close()
    return requested


def check_trackers(url: str, child_directed: bool, loader=playwright_requests) -> dict:
    try:
        requested = loader(url)
    except Exception as exc:  # a browser failure must not fail the whole scan
        return {'status': 'needs_evidence', 'message': f'The tracker check could not run ({type(exc).__name__}).'}
    if requested is None:
        return {'status': 'needs_evidence',
                'message': 'Tracker detection needs Playwright, which is not installed on the server.'}
    hits = sorted({(classify(u), urlparse(u).hostname) for u in requested if classify(u)})
    if not hits:
        return {'status': 'pass', 'message': 'No known tracker loaded before consent.',
                'child_directed': child_directed}
    note = ' The site is marked as child-directed (R-14.5).' if child_directed else ''
    return {'status': 'fail', 'message': f'{len(hits)} tracker(s) loaded before any consent.{note}',
            'trackers': [{'category': c, 'host': h} for c, h in hits], 'child_directed': child_directed}


def scan(url: str, *, child_directed: bool = False, client=None, tracker_loader=playwright_requests) -> dict:
    """Scan one page. Returns {'url', 'checks': {code: {...}}, 'policy_url'}."""
    import httpx
    from bs4 import BeautifulSoup

    url = normalise(url)
    own = client is None
    client = client or httpx.Client(follow_redirects=False, timeout=TIMEOUT)
    try:
        if not robots_allows(client, url):
            skipped = {'status': 'needs_evidence', 'message': 'robots.txt does not allow this page to be scanned.'}
            return {'url': url, 'checks': {c: dict(skipped) for c in CODES}, 'policy_url': ''}
        https, page = check_https(client, url)
        if page is None or page.status >= 400:
            raise ScanError('The page could not be loaded.')
        soup = BeautifulSoup(page.text, 'html.parser')
        policy = check_policy_link(soup, page.url)
        checks = {
            'T-WEB-HTTPS': https,
            'T-WEB-POLICY-LINK': policy,
            'T-WEB-CONSENT-BANNER': check_banner(soup, page.text),
            'T-WEB-TRACKERS-PRECONSENT': check_trackers(page.url, child_directed, tracker_loader),
            'T-WEB-PRETICKED': check_preticked(soup),
            'T-WEB-CONTACT': check_contact(soup, page.url),
        }
        return {'url': url, 'final_url': page.url, 'checks': checks, 'policy_url': policy.get('policy_url', '')}
    except httpx.HTTPError as exc:
        raise ScanError(f'The site could not be reached ({type(exc).__name__}).') from exc
    finally:
        if own:
            client.close()
