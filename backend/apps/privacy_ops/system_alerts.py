"""
The other alert sources of BUILD_SPEC 10.4: a check changing from pass to fail, a
device going stale, a connector error and evidence expiring within 30 days. New
mismatches are raised by the rule engine when it creates them.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from .alerts import raise_alert

EVIDENCE_WARNING_DAYS = 30
RECENT_DAYS = 7


def scan(tenant, now=None) -> int:
    from apps.compliance.models import TestResult
    from apps.evidence.models import Evidence
    from apps.integrations.models import Integration
    from apps.inventory.models import Device
    from apps.reporting.queries import DEVICE_STALE_DAYS

    now = now or timezone.now()
    tid = getattr(tenant, 'pk', tenant)
    raised = 0

    history: dict = {}
    for r in (TestResult.objects.for_tenant(tid).filter(source='automatic', evaluated_at__gte=now - timedelta(
            days=RECENT_DAYS)).select_related('test').order_by('-evaluated_at')):
        history.setdefault((r.test_id, r.resource_id), []).append(r)
    older = {}
    for (test_id, resource_id), rows in history.items():
        if rows[0].status == 'fail':
            prev = rows[1] if len(rows) > 1 else older.get((test_id, resource_id))
            if prev is None:
                prev = (TestResult.objects.for_tenant(tid).filter(test_id=test_id, resource_id=resource_id,
                                                                  evaluated_at__lt=rows[0].evaluated_at)
                        .order_by('-evaluated_at').first())
            if prev is not None and prev.status == 'pass':
                r = rows[0]
                raised += raise_alert(tid, 'check_failed', f'check:{r.pk}', severity='warning',
                                      title=f'{r.test.code} changed from pass to fail',
                                      message=f'{r.test.name} ({r.resource_id or "organisation"})',
                                      object_type='test_result', object_id=str(r.pk))

    stale_cutoff = now - timedelta(days=DEVICE_STALE_DAYS)
    for d in Device.objects.for_tenant(tid).filter(agent_last_check__lt=stale_cutoff):
        raised += raise_alert(tid, 'device_stale', f'device:{d.pk}:{d.agent_last_check:%Y%m%d}',
                              title=f'Device {d.hostname or d.serial_number or d.pk} has not reported for '
                                    f'{DEVICE_STALE_DAYS} days', object_type='device', object_id=str(d.pk))

    for i in Integration.objects.for_tenant(tid).filter(status='error'):
        stamp = f'{i.updated_at:%Y%m%d%H%M}'
        raised += raise_alert(tid, 'connector_error', f'connector:{i.pk}:{stamp}', severity='critical',
                              title=f'{i.get_type_display()} connector error', message=i.last_error[:500],
                              object_type='integration', object_id=str(i.pk))

    for e in Evidence.objects.for_tenant(tid).filter(retention_until__gt=now,
                                                     retention_until__lte=now + timedelta(days=EVIDENCE_WARNING_DAYS)):
        raised += raise_alert(tid, 'evidence_expiring', f'evidence:{e.pk}', severity='info',
                              title=f'Evidence "{e.title or e.file_name}" expires on {e.retention_until:%Y-%m-%d}',
                              object_type='evidence', object_id=str(e.pk))
    return raised
