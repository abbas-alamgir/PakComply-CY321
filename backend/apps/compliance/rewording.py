"""
Optional AI rewording of recommendations (BUILD_SPEC 9.5, Phase 8).

Runs only when LLM_PROVIDER is set AND the organisation switched on
"ai_rewording". The rewrite may tailor the wording to the organisation but
must never change the legal reference or any fine amount: the code checks
that the reference and every amount are still present, and that no new
section or amount was added. If not, or on any error, the template text is
kept.
"""
from __future__ import annotations

import logging
import os
import re

from django.conf import settings

logger = logging.getLogger(__name__)

SECTION = re.compile(r'\bs\.\s?\d+[A-Z]?(?:\(\w+\))*', re.IGNORECASE)
AMOUNT = re.compile(r'(?:PKR|Rs\.?)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|crore|lakh))?', re.IGNORECASE)
MAX_LEN = 1200
MAX_PER_RUN = 40  # bounds the time and cost of one evaluation
PROMPT = (
    'Rewrite this compliance recommendation for a {size} organisation in the {sector} sector in Pakistan. '
    'Keep it to at most three plain sentences. Keep the legal reference "{ref}" and every amount exactly as '
    'written. Do not add any other section number, amount, deadline or promise. Return only the rewritten text.'
    '\n\nRecommendation: {text}'
)


def enabled(tenant) -> bool:
    return bool(getattr(settings, 'LLM_PROVIDER', '')) and bool((tenant.settings_json or {}).get('ai_rewording'))


def _norm(values) -> set[str]:
    return {re.sub(r'\s+', '', v).lower() for v in values}


def is_safe(original: str, reference: str, rewritten: str) -> bool:
    """The reference and every amount survive; nothing new is invented."""
    if not rewritten or len(rewritten) > MAX_LEN:
        return False
    if re.sub(r'\s+', '', reference).lower() not in re.sub(r'\s+', '', rewritten).lower():
        return False
    before_sections = _norm(SECTION.findall(original)) | _norm(SECTION.findall(reference))
    if not _norm(SECTION.findall(rewritten)) <= before_sections:
        return False
    return _norm(AMOUNT.findall(original)) == _norm(AMOUNT.findall(rewritten))


def call_llm(prompt: str) -> str:
    if getattr(settings, 'LLM_PROVIDER', '') != 'anthropic':
        raise RuntimeError('Unsupported LLM provider.')
    api_key = os.environ.get('ANTHROPIC_API_KEY', '')
    if not api_key:
        raise RuntimeError('ANTHROPIC_API_KEY is not set.')
    import httpx
    resp = httpx.post(
        'https://api.anthropic.com/v1/messages', timeout=getattr(settings, 'LLM_REWORD_TIMEOUT', 20),
        headers={'x-api-key': api_key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'},
        json={'model': getattr(settings, 'LLM_MODEL', '') or 'claude-sonnet-5-5', 'max_tokens': 400,
              'messages': [{'role': 'user', 'content': prompt}]},
    )
    resp.raise_for_status()
    return ''.join(b.get('text', '') for b in resp.json().get('content', [])).strip()


def reword(text: str, reference: str, tenant, call=None) -> tuple[str, bool]:
    """Returns (text, reworded). Falls back to the template text on any problem."""
    original = text if reference.lower() in text.lower() else f'{text} ({reference})'
    prompt = PROMPT.format(size=tenant.size or 'small', sector=tenant.sector or 'general', ref=reference,
                           text=original)
    try:
        out = (call or call_llm)(prompt).strip().strip('"')
    except Exception as exc:  # network, quota, parsing: keep the template
        logger.warning('recommendation_reword_failed', extra={'error': type(exc).__name__})
        return text, False
    if is_safe(original, reference, out):
        return out, True
    logger.info('recommendation_reword_rejected')
    return text, False
