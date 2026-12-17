"""
One clock engine for every statutory deadline (BUILD_SPEC 11.1).

Durations and alert thresholds come from ``settings.PRIVACY_CLOCKS`` so they can
change without a code change. ``check_clocks`` raises each threshold alert once
(alerts are de-duplicated by key) and writes the T-CLK-* test results.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

DEFAULT_CLOCKS = {
    'breach': {'hours': 72, 'alert_hours': [24, 48, 66, 72]},
    'access': {'days': 30, 'extension_days': 14, 'alert_pct': [50, 80, 100]},
    'correction': {'days': 30, 'extension_days': 14, 'alert_pct': [50, 80, 100]},
    'erasure': {'days': 14, 'alert_pct': [50, 80, 100]},
    'object': {'days': 21, 'alert_pct': [50, 80, 100]},
    'other_request': {'days': 30, 'alert_pct': [50, 80, 100]},
    'commencement': {'days': 183, 'alert_pct': [50, 80, 100]},
}
DSR_TEST = {'access': 'T-CLK-DSR-ACCESS', 'correction': 'T-CLK-DSR-CORRECT', 'erasure': 'T-CLK-DSR-ERASE',
            'object': 'T-CLK-DSR-DISTRESS'}


def config(kind: str) -> dict:
    clocks = getattr(settings, 'PRIVACY_CLOCKS', None) or DEFAULT_CLOCKS
    return clocks.get(kind) or clocks['other_request']


def request_kind(dsr_type: str) -> str:
    return dsr_type if dsr_type in DSR_TEST else 'other_request'


def duration(kind: str) -> timedelta:
    c = config(kind)
    return timedelta(hours=c['hours']) if 'hours' in c else timedelta(days=c['days'])


def thresholds(kind: str) -> list[tuple[str, float]]:
    """(label, fraction of the allowed time) pairs, in order."""
    c = config(kind)
    if 'alert_hours' in c:
        total = c['hours']
        return [(f'{h}h', h / total) for h in c['alert_hours']]
    return [(f'{p}%', p / 100) for p in c['alert_pct']]


@dataclass
class ClockState:
    start: datetime
    due: datetime
    elapsed_pct: float
    remaining_seconds: int
    overdue: bool
    reached: list[str]

    def as_dict(self):
        return {'start': self.start, 'due': self.due, 'elapsed_pct': round(self.elapsed_pct, 1),
                'remaining_seconds': self.remaining_seconds, 'overdue': self.overdue, 'reached': self.reached}


def state(kind: str, start: datetime, due: datetime, now: datetime) -> ClockState:
    total = (due - start).total_seconds() or 1
    frac = (now - start).total_seconds() / total
    return ClockState(start, due, max(frac, 0) * 100, int((due - now).total_seconds()), now > due,
                      [label for label, f in thresholds(kind) if frac >= f])


def breach_state(breach, now=None) -> ClockState:
    now = now or timezone.now()
    return state('breach', breach.aware_at, breach.aware_at + duration('breach'), now)


def request_state(dsr, now=None) -> ClockState:
    now = now or timezone.now()
    return state(request_kind(dsr.type), dsr.received_at, dsr.effective_due_at, now)


def breach_notified_late(breach) -> bool:
    deadline = breach.aware_at + duration('breach')
    notified = breach.commission_notified_at
    return notified is None or notified > deadline


# --- Results and alerts -----------------------------------------------------------

def _breach_result(b, now) -> str:
    deadline = b.aware_at + duration('breach')
    if b.commission_notified_at:
        if b.commission_notified_at <= deadline:
            return 'pass'
        return 'partial' if b.delay_reason.strip() else 'fail'
    if now <= deadline:
        return 'pass'  # on track
    return 'partial' if b.delay_reason.strip() else 'fail'


def _request_result(r, now) -> str:
    due = r.effective_due_at
    if r.status == 'extended' and not (r.extension_reason.strip() and r.commission_notified_at):
        return 'partial'
    if r.closed_at:
        return 'pass' if r.closed_at <= due else 'fail'
    return 'pass' if now <= due else 'fail'


def check_clocks(tenant, now=None) -> dict:
    """Raise due alerts and write T-CLK results for one organisation."""
    from apps.compliance.models import TestDefinition, TestResult

    from . import alerts
    from .models import Breach, DataSubjectRequest

    now = now or timezone.now()
    tenant_id = getattr(tenant, 'pk', tenant)
    tests = {t.code: t for t in TestDefinition.objects.filter(code__startswith='T-CLK-', active=True)}
    raised, results = 0, []

    for b in Breach.objects.for_tenant(tenant_id):
        if b.status != 'closed' and b.commission_notified_at is None:
            st = breach_state(b, now)
            for label in st.reached:
                overdue = label == thresholds('breach')[-1][0]
                raised += alerts.raise_alert(
                    tenant_id, 'clock', f'breach:{b.pk}:{label}',
                    title=(f'Breach {b.reference} is past the 72-hour deadline' if overdue
                           else f'Breach {b.reference}: {label} of 72 hours used'),
                    severity='critical' if overdue or label == '66h' else 'warning',
                    object_type='breach', object_id=str(b.pk))
        if 'T-CLK-BREACH-72' in tests:
            results.append(TestResult(tenant_id=tenant_id, test=tests['T-CLK-BREACH-72'], source='automatic',
                                      resource_id=str(b.pk), status=_breach_result(b, now), evaluated_at=now,
                                      detail_json={'reference': b.reference}))

    for r in DataSubjectRequest.objects.for_tenant(tenant_id):
        kind = request_kind(r.type)
        if r.status in ('open', 'extended'):
            st = request_state(r, now)
            due_key = r.effective_due_at.isoformat()
            for label in st.reached:
                overdue = label == '100%'
                raised += alerts.raise_alert(
                    tenant_id, 'clock', f'request:{r.pk}:{due_key}:{label}',
                    title=(f'Request {r.reference} is overdue' if overdue
                           else f'Request {r.reference}: {label} of the allowed time used'),
                    severity='critical' if overdue else 'warning', object_type='data_subject_request',
                    object_id=str(r.pk))
        code = DSR_TEST.get(kind)
        if code in tests:
            results.append(TestResult(tenant_id=tenant_id, test=tests[code], source='automatic',
                                      resource_id=str(r.pk), status=_request_result(r, now), evaluated_at=now,
                                      detail_json={'reference': r.reference}))

    raised += _commencement(tenant_id, now)
    TestResult.objects.bulk_create(results)
    return {'alerts': raised, 'results': len(results)}


def _commencement(tenant_id, now) -> int:
    from apps.compliance.models import Framework

    from . import alerts

    fw = Framework.objects.exclude(effective_date=None).order_by('-effective_date').first()
    if fw is None:
        return 0
    start = timezone.make_aware(datetime.combine(fw.effective_date, datetime.min.time()))
    st = state('commencement', start, start + duration('commencement'), now)
    return sum(alerts.raise_alert(tenant_id, 'clock', f'commencement:{fw.code}:{label}',
                                  title=f'Security measures deadline: {label} of 6 months used',
                                  severity='critical' if label == '100%' else 'warning',
                                  object_type='framework', object_id=fw.code) for label in st.reached)
