"""
Website tests (BUILD_SPEC 8.6). The scanner (apps.website.scanner) stores one
result per test code in the website Resource's ``state_json['checks']``;
these functions return it so the engine writes TestResults, tasks and evidence.
"""
from __future__ import annotations

from typing import Any

STATUSES = {'pass', 'fail', 'partial', 'needs_evidence', 'not_applicable'}


def _from_scan(code: str):
    def check(tenant, resource) -> tuple[str, dict[str, Any]]:
        if resource.type != 'website':
            return 'not_applicable', {'reason': 'Resource is not a website'}
        result = ((resource.state_json or {}).get('checks') or {}).get(code)
        if not isinstance(result, dict) or result.get('status') not in STATUSES:
            return 'needs_evidence', {'message': 'The website scan has no result for this check.'}
        return result['status'], {k: v for k, v in result.items() if k != 'status'}

    check.__name__ = check.__qualname__ = 'check_' + code.lower().replace('-', '_')
    check.__doc__ = f'{code}: result of the last website scan.'
    return check


check_web_https = _from_scan('T-WEB-HTTPS')
check_web_policy_link = _from_scan('T-WEB-POLICY-LINK')
check_web_consent_banner = _from_scan('T-WEB-CONSENT-BANNER')
check_web_trackers_preconsent = _from_scan('T-WEB-TRACKERS-PRECONSENT')
check_web_preticked = _from_scan('T-WEB-PRETICKED')
check_web_contact = _from_scan('T-WEB-CONTACT')
