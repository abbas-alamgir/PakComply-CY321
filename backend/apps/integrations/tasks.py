"""
Celery tasks (BUILD_SPEC 4.2). The beat schedule is in settings
(CELERY_BEAT_SCHEDULE): connectors daily at 02:00 Pakistan time, deadline
clocks every 15 minutes. A provider outage or rate limit is retried up to 3
times with exponential backoff; any other failure marks the integration
``error`` straight away and raises a connector-error alert.
"""
from __future__ import annotations

import logging

from celery import shared_task
from django.core.management import call_command

from apps.core import rls

from .connectors import TransientConnectorError
from .models import Integration

logger = logging.getLogger(__name__)
MAX_RETRIES = 3


def backoff(retries: int) -> int:
    """60 s, 120 s, 240 s ... at most 30 minutes, with jitter."""
    import secrets

    return min(60 * 2 ** retries, 1800) + secrets.randbelow(30)


@shared_task(bind=True, max_retries=MAX_RETRIES)
def run_integration(self, integration_id: str, trigger: str = 'schedule') -> str | None:
    from . import sync

    with rls.rls_bypass():
        integration = Integration.all_objects.select_related('tenant').filter(pk=integration_id).first()
    if integration is None or integration.status == 'disabled':
        return None
    retries = self.request.retries or 0
    try:
        with rls.tenant_scope(integration.tenant_id):
            row = sync.run(integration, trigger=trigger, final=retries >= MAX_RETRIES)
    except TransientConnectorError as exc:
        if retries >= MAX_RETRIES:
            raise
        if self.request.is_eager:  # no broker (development, tests): retry inline straight away
            again = run_integration.apply(args=(integration_id, trigger), retries=retries + 1)
            return again.get(disable_sync_subtasks=False)
        raise self.retry(exc=exc, countdown=backoff(retries)) from None
    return str(row.pk)


@shared_task
def run_scheduled() -> int:
    """Queue every enabled live integration on the daily schedule."""
    with rls.rls_bypass():
        ids = [str(pk) for pk in Integration.all_objects.filter(schedule='daily', type__in=Integration.LIVE_TYPES)
               .exclude(status='disabled').exclude(credential_enc='').values_list('pk', flat=True)]
    for pk in ids:
        try:
            run_integration.delay(pk)
        except TransientConnectorError:  # only when tasks run inline (no broker): already recorded
            logger.info('Connector run will be retried at the next schedule', extra={'integration_id': pk})
    return len(ids)


@shared_task
def check_clocks() -> None:
    call_command('check_clocks')
