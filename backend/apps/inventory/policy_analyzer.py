"""
Privacy Policy Analyzer (BUILD_SPEC 8.5, feature P4).

Text comes from an upload (PDF or DOCX), a URL or pasted text. Mode A (AI)
runs only when ``LLM_PROVIDER`` is set, and every quote it returns is checked
against the text: a quote that is not in the text is dropped. Mode B
(keywords) is always available and is the fallback when the AI call fails.
"""
from __future__ import annotations

import difflib
import io
import ipaddress
import json
import logging
import os
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .keyword_rules import EXTRA_ITEMS, NOTICE_ITEMS, RULES, status_for

logger = logging.getLogger(__name__)

MAX_TEXT = 200_000
MAX_REDIRECTS = 3
FETCH_TIMEOUT = 15
FUZZY_THRESHOLD = 0.85
ALL_ITEMS = NOTICE_ITEMS + EXTRA_ITEMS

COUNTRIES = {
    'united states': 'US', 'usa': 'US', 'united kingdom': 'GB', 'uk': 'GB', 'ireland': 'IE',
    'germany': 'DE', 'france': 'FR', 'netherlands': 'NL', 'singapore': 'SG', 'india': 'IN',
    'china': 'CN', 'united arab emirates': 'AE', 'uae': 'AE', 'saudi arabia': 'SA', 'qatar': 'QA',
    'canada': 'CA', 'australia': 'AU', 'japan': 'JP', 'turkey': 'TR', 'malaysia': 'MY',
    'bahrain': 'BH', 'pakistan': 'PK',
}


class AnalyzerError(ValueError):
    """Bad input (unreadable file, refused URL, text too long)."""


# --- Text extraction ---------------------------------------------------------------

def text_from_file(upload) -> str:
    name = (getattr(upload, 'name', '') or '').lower()
    data = upload.read()
    if data.startswith(b'%PDF'):
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            return '\n'.join((p.extract_text() or '') for p in reader.pages)
        except Exception as exc:  # pypdf raises many types on malformed input
            raise AnalyzerError('The PDF could not be read.') from exc
    if data.startswith(b'PK') and name.endswith('.docx'):
        import docx
        try:
            return '\n'.join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
        except Exception as exc:
            raise AnalyzerError('The DOCX file could not be read.') from exc
    raise AnalyzerError('Upload a PDF or DOCX file.')


def _check_public_host(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise AnalyzerError('Only http and https URLs can be fetched.')
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == 'https' else 80))
    except socket.gaierror as exc:
        raise AnalyzerError('The address could not be resolved.') from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise AnalyzerError('Private, loopback and reserved addresses cannot be fetched.')


def text_from_url(url: str) -> str:
    """Fetch a page: at most 3 redirects, public addresses only, 15 s timeout."""
    import httpx
    from bs4 import BeautifulSoup

    with httpx.Client(follow_redirects=False, timeout=FETCH_TIMEOUT) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _check_public_host(url)
            resp = client.get(url, headers={'User-Agent': 'PakComply-PolicyAnalyzer'})
            if resp.is_redirect:
                url = urljoin(url, resp.headers.get('location', ''))
                continue
            if resp.status_code != 200:
                raise AnalyzerError(f'The page returned HTTP {resp.status_code}.')
            soup = BeautifulSoup(resp.text[: MAX_TEXT * 5], 'html.parser')
            for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'noscript']):
                tag.decompose()
            return soup.get_text('\n', strip=True)
    raise AnalyzerError('Too many redirects.')


# --- Analysis ----------------------------------------------------------------------

_SENTENCE = re.compile(r'[^.!?۔\n]+[.!?۔]?')


def sentences(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _SENTENCE.finditer(text) if m.group().strip()]


def detect_languages(text: str) -> dict:
    has_ur = bool(re.search(r'[؀-ۿ]', text))
    has_en = bool(re.search(r'[A-Za-z]{3,}', text))
    primary = ''
    try:
        from langdetect import DetectorFactory, detect
        DetectorFactory.seed = 0
        primary = detect(text[:5000]) if text.strip() else ''
    except Exception:  # langdetect raises on text with no features
        primary = ''
    other = primary not in ('', 'en', 'ur') and not (has_en or has_ur)
    return {'primary': primary, 'english': has_en, 'urdu': has_ur, 'other_language': other}


def _quote(text: str, start: int, end: int) -> dict:
    for s, e in sentences(text):
        if s <= start < e:
            start, end = s, e
            break
    q = text[start:end].strip()[:240]
    real_start = text.find(q, start)
    return {'text': q, 'start': real_start, 'end': real_start + len(q)}


def keyword_items(text: str) -> dict:
    items = {}
    for item in ALL_ITEMS:
        weight, quotes = 0, []
        for pattern, w in RULES[item]:
            m = pattern.search(text)
            if m:
                weight += w
                if len(quotes) < 2:
                    q = _quote(text, m.start(), m.end())
                    if q['text'] not in [x['text'] for x in quotes]:
                        quotes.append(q)
        status = status_for(weight)
        items[item] = {'status': status, 'quotes': quotes if status != 'missing' else [],
                       'reason': f'Keyword weight {weight}.'}
    return items


def verify_quotes(text: str, items: dict) -> tuple[dict, int]:
    """Drop every quote that does not appear in the text. Returns (items, dropped)."""
    dropped = 0
    for item in items.values():
        kept = []
        for q in (item.get('quotes') or [])[:2]:
            qt = (q.get('text') or '').strip() if isinstance(q, dict) else ''
            pos = text.find(qt) if qt else -1
            if pos < 0:
                dropped += 1
                continue
            kept.append({'text': qt, 'start': pos, 'end': pos + len(qt)})
        item['quotes'] = kept
    return items, dropped


LLM_PROMPT = (
    'You check a privacy notice against Pakistan PDPB 2023. For each item key below, return JSON '
    '{"<key>": {"status": "present"|"missing"|"unclear", "quotes": [{"text": "<exact short quote>"}], '
    '"reason": "<one sentence>"}}. Quote at most 2 short passages copied exactly from the notice. '
    'Return only JSON. Items: '
)


def llm_items(text: str) -> tuple[dict, str]:
    """Mode A. Returns (items, model name). Raises on any API failure."""
    provider = getattr(settings, 'LLM_PROVIDER', '')
    if provider != 'anthropic':
        raise RuntimeError(f'Unsupported LLM provider: {provider}')
    import httpx
    model = getattr(settings, 'LLM_MODEL', '') or 'claude-sonnet-5-5'
    api_key = os.environ.get('ANTHROPIC_API_KEY', '')
    if not api_key:
        raise RuntimeError('ANTHROPIC_API_KEY is not set.')
    merged: dict = {}
    for i in range(0, len(text), 30_000):
        chunk = text[i:i + 30_000]
        resp = httpx.post(
            'https://api.anthropic.com/v1/messages', timeout=60,
            headers={'x-api-key': api_key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'},
            json={'model': model, 'max_tokens': 4000,
                  'messages': [{'role': 'user', 'content': LLM_PROMPT + ', '.join(ALL_ITEMS) + '\n\n' + chunk}]},
        )
        resp.raise_for_status()
        body = ''.join(b.get('text', '') for b in resp.json().get('content', []))
        data = json.loads(body[body.find('{'): body.rfind('}') + 1])
        for key in ALL_ITEMS:
            got = data.get(key) or {}
            prev = merged.get(key)
            rank = {'present': 2, 'unclear': 1, 'missing': 0}
            if prev is None or rank.get(got.get('status'), 0) > rank.get(prev['status'], 0):
                merged[key] = {'status': got.get('status') if got.get('status') in rank else 'unclear',
                               'quotes': got.get('quotes') or [], 'reason': str(got.get('reason', ''))[:500]}
    return merged, model


def named_vendors(text: str, vendor_names: list[str]) -> set[str]:
    """Vendor names found in the text (fuzzy match, threshold 0.85)."""
    lowered = text.lower()
    words = re.findall(r'[\w&.-]+', lowered)
    found = set()
    for name in vendor_names:
        n = name.lower().strip()
        if not n:
            continue
        if n in lowered:
            found.add(name)
            continue
        size = len(n.split())
        for i in range(len(words) - size + 1):
            if difflib.SequenceMatcher(None, n, ' '.join(words[i:i + size])).ratio() >= FUZZY_THRESHOLD:
                found.add(name)
                break
    return found


def named_countries(text: str) -> set[str]:
    lowered = text.lower()
    return {iso for name, iso in COUNTRIES.items() if re.search(rf'\b{re.escape(name)}\b', lowered)}


@dataclass
class Outcome:
    analysis: object
    dropped_quotes: int


def analyse(policy_document, now=None) -> Outcome:
    """Analyse one notice version, update the vendor register and write TestResults."""
    from apps.compliance.models import TestDefinition, TestResult

    from .models import CrossBorderTransfer, PolicyAnalysis, Vendor

    now = now or timezone.now()
    tenant = policy_document.tenant
    text = policy_document.text
    analyzer, model_name, note, dropped = 'keyword', '', '', 0
    items = None
    if getattr(settings, 'LLM_PROVIDER', ''):
        try:
            raw, model_name = llm_items(text)
            items, dropped = verify_quotes(text, raw)
            analyzer = 'llm'
        except Exception as exc:  # any API or parsing failure falls back to Mode B
            logger.warning('policy_analyzer_llm_failed', extra={'error': type(exc).__name__})
            note = 'The AI analysis failed, so the keyword analysis was used.'
    if items is None:
        items = keyword_items(text)
        model_name = ''
    present = sum(1 for k in NOTICE_ITEMS if items[k]['status'] == 'present')
    score = round(present / len(NOTICE_ITEMS), 4)
    languages = detect_languages(text)

    vendors = list(Vendor.objects.for_tenant(tenant).filter(handles_personal_data=True))
    found = named_vendors(text, [v.name for v in vendors])
    countries = named_countries(text)
    unnamed = [v.name for v in vendors if v.name not in found]
    undisclosed = sorted({t.destination_country for t in CrossBorderTransfer.objects.for_tenant(tenant)
                          if t.destination_country not in countries})
    result = {
        'items': items, 'notice_items': NOTICE_ITEMS, 'extra_items': EXTRA_ITEMS,
        'missing': [k for k in NOTICE_ITEMS if items[k]['status'] == 'missing'],
        'languages': languages, 'named_vendors': sorted(found), 'named_countries': sorted(countries),
        'unnamed_vendors': unnamed, 'undisclosed_transfer_countries': undisclosed,
        'dropped_quotes': dropped, 'note': note,
    }
    with transaction.atomic():
        analysis = PolicyAnalysis.objects.create(
            tenant=tenant, policy_document=policy_document, analyzer=analyzer, model_name=model_name,
            result_json=result, score=score,
        )
        for v in vendors:
            if v.listed_in_notice_source != 'manual':
                v.listed_in_notice = v.name in found
                v.listed_in_notice_source = 'analyzer'
                v.save(update_fields=['listed_in_notice', 'listed_in_notice_source', 'updated_at'])
        missing_items = result['missing']
        unclear = [k for k in NOTICE_ITEMS if items[k]['status'] == 'unclear']
        items_status = 'pass' if not missing_items and not unclear and not undisclosed else (
            'fail' if len(missing_items) > 3 else 'partial')
        statuses = {
            'T-POL-NOTICE-ITEMS': (items_status, {'missing': missing_items, 'unclear': unclear,
                                                  'undisclosed_transfer_countries': undisclosed}),
            'T-POL-LANGUAGE': ('pass' if languages['english'] or languages['urdu'] else 'fail', languages),
            'T-POL-WITHDRAWAL': ('pass' if items['withdrawal_of_consent']['status'] == 'present' else 'fail', {}),
            'T-POL-GRIEVANCE': ('pass' if items['grievance_channel']['status'] == 'present' else 'fail', {}),
        }
        tests = {t.code: t for t in TestDefinition.objects.filter(code__in=statuses)}
        for code, (st, detail) in statuses.items():
            if code in tests:
                TestResult.objects.create(tenant=tenant, test=tests[code], source='automatic',
                                          resource_id='privacy_notice', status=st, evaluated_at=now,
                                          detail_json={'analysis_id': str(analysis.pk),
                                                       'policy_document_id': str(policy_document.pk), **detail})
    from .data_tests import run_data_tests
    run_data_tests(tenant, now)
    return Outcome(analysis, dropped)
