"""
Data tests (BUILD_SPEC 9.1, kind ``data``): checks on the ROPA, the vendor
register and cross-border transfers. Each run writes one automatic TestResult
per (test, record). A record that has been deleted gets ``not_applicable`` so
its old result stops counting.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from .models import CrossBorderTransfer, ProcessingActivity, Vendor

NA = 'not_applicable'


def _purpose(a):
    return 'pass' if a.purpose.strip() and a.categories.exists() else 'fail'


def _legal_basis(a):
    if not a.legal_basis:
        return 'fail'
    if a.legal_basis == 'legitimate_interest' and not a.legal_basis_note.strip():
        return 'partial'
    return 'pass'


def _retention(a):
    has_period, has_mech = a.retention_period_days is not None, bool(a.retention_mechanism.strip())
    return 'pass' if has_period and has_mech else ('partial' if has_period or has_mech else 'fail')


def _sensitive(a):
    if a.highest_data_class == 'ordinary':
        return NA
    return 'pass' if a.explicit_consent_obtained and a.sensitive_condition.strip() else 'fail'


def _child(a):
    if not a.children_data:
        return NA
    return 'pass' if a.age_verification and a.parental_consent else 'fail'


def _profiling(a):
    if not a.automated_decisions:
        return NA
    return 'pass' if a.explicit_consent_obtained else 'fail'


def _contract(v, now):
    if v.role != 'processor' or not v.handles_personal_data:
        return NA
    return 'pass' if v.contract_evidence_id else 'fail'


def _review(v, now):
    if v.role != 'processor' or not v.handles_personal_data:
        return NA
    if v.last_review_at and v.last_review_at >= now - timedelta(days=365):
        return 'pass'
    return 'fail'


def _notice(v, now):
    if not v.handles_personal_data:
        return NA
    return {True: 'pass', False: 'fail'}.get(v.listed_in_notice, 'needs_evidence')


def _transfer(t):
    if not t.basis:
        return 'fail'
    return 'pass' if t.evidence_id else 'partial'


ACTIVITY_TESTS = {
    'T-INV-PURPOSE': _purpose, 'T-INV-LEGALBASIS': _legal_basis, 'T-INV-RETENTION': _retention,
    'T-INV-SENSITIVE': _sensitive, 'T-INV-CHILD': _child, 'T-INV-PROFILING': _profiling,
}
VENDOR_TESTS = {'T-VEN-CONTRACT': _contract, 'T-VEN-REVIEW': _review, 'T-VEN-NOTICE': _notice}
TRANSFER_TESTS = {'T-XB-BASIS': _transfer}
ALL_CODES = [*ACTIVITY_TESTS, *VENDOR_TESTS, *TRANSFER_TESTS]


def run_data_tests(tenant, now=None) -> int:
    """Run every data test for one organisation. Returns the number of results written."""
    from apps.compliance.models import TestDefinition, TestResult

    now = now or timezone.now()
    tenant = getattr(tenant, 'pk', tenant)  # a Tenant or its id
    tests = {t.code: t for t in TestDefinition.objects.filter(code__in=ALL_CODES, active=True)}
    activities = list(ProcessingActivity.objects.for_tenant(tenant).prefetch_related('categories'))
    vendors = list(Vendor.objects.for_tenant(tenant))
    transfers = list(CrossBorderTransfer.objects.for_tenant(tenant))
    rows = []

    def emit(code, obj, status):
        if code in tests:
            rows.append(TestResult(tenant_id=tenant, test=tests[code], source='automatic', resource_id=str(obj.pk),
                                   status=status, evaluated_at=now, detail_json={'name': str(obj)}))

    for a in activities:
        for code, fn in ACTIVITY_TESTS.items():
            emit(code, a, fn(a))
    for v in vendors:
        for code, fn in VENDOR_TESTS.items():
            emit(code, v, fn(v, now))
    for t in transfers:
        for code, fn in TRANSFER_TESTS.items():
            emit(code, t, fn(t))

    # Records deleted since the last run: mark their latest result not applicable.
    live = {str(o.pk) for o in (*activities, *vendors, *transfers)}
    stale = (TestResult.objects.for_tenant(tenant).filter(test__code__in=ALL_CODES, source='automatic')
             .exclude(resource_id__in=live).exclude(status=NA)
             .values_list('test_id', 'resource_id').distinct())
    by_id = {t.pk: t for t in tests.values()}
    for test_id, resource_id in stale:
        latest = (TestResult.objects.for_tenant(tenant).filter(test_id=test_id, resource_id=resource_id)
                  .order_by('-evaluated_at').values_list('status', flat=True).first())
        if latest != NA and test_id in by_id:
            rows.append(TestResult(tenant_id=tenant, test=by_id[test_id], source='automatic', resource_id=resource_id,
                                   status=NA, evaluated_at=now, detail_json={'reason': 'record deleted'}))
    TestResult.objects.bulk_create(rows)
    return len(rows)
