"""
One connector run, BUILD_SPEC 4.2 steps 2-8:

2. the connector reads the provider; the raw metadata is kept on a ConnectorRun;
3. the normalizer turns it into Resources (a snapshot only when state changed);
4-5. the test engine evaluates every applicable test; a fail creates a Task;
6-8. findings and mismatches are recomputed and alerts raised (pass -> fail,
   connector error).

Credentials are decrypted only inside the connector. Error messages are
scrubbed of every credential value before they are stored or logged.
"""
from __future__ import annotations

import json
import logging

from django.utils import timezone

from apps.compliance.engine import ingest
from apps.inventory.models import DataStore, ProviderRegion, Resource
from apps.inventory.normalizer import CanonicalNormalizer

from .connectors import ConnectorError, TransientConnectorError, get_connector
from .models import ConnectorRun, Integration

logger = logging.getLogger(__name__)

# Which tests run on each resource type a live connector produces.
TESTS_BY_TYPE = {
    'user_account': ('T-IDP-MFA-ALL', 'T-IDP-ADMIN-MFA', 'T-IDP-INACTIVE-90', 'T-IDP-ADMIN-COUNT'),
    'storage': ('T-CLD-S3-ENC', 'T-CLD-S3-PUBLIC', 'T-XB-01'),
    'database': ('T-CLD-RDS-ENC', 'T-CLD-RDS-PUBLIC', 'T-XB-01'),
}
KIND = {'storage': 'bucket', 'database': 'database'}


def _secrets(integration: Integration) -> list[str]:
    """Every string in the stored credential long enough to matter, for scrubbing."""
    try:
        value = json.loads(integration.get_credential() or '{}')
    except ValueError:
        value = integration.get_credential()
    found: list[str] = []

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str) and len(v) >= 6:
            found.append(v)
            found.extend(line for line in v.splitlines() if len(line) >= 6)  # PEM key lines

    walk(value)
    return sorted(set(found), key=len, reverse=True)


def safe_message(exc: BaseException, integration: Integration) -> str:
    """A user-facing error with no credential in it."""
    if isinstance(exc, ConnectorError):
        text = str(exc)
    else:  # unexpected: never echo the message, it may quote provider responses
        text = f'Unexpected error in the connector ({type(exc).__name__}).'
    for secret in _secrets(integration):
        text = text.replace(secret, '[redacted]')
    return text[:1000]


def _sync_data_store(tenant, resource: Resource, provider: str) -> None:
    country = (ProviderRegion.objects.filter(provider=provider, region=resource.region)
               .values_list('country', flat=True).first() or '')
    state = resource.state_json or {}
    enc = state.get('encrypted', state.get('storage_encrypted'))
    DataStore.objects.update_or_create(
        tenant=tenant, resource=resource,
        defaults={'region': resource.region, 'provider': provider, 'country': country,
                  'in_pakistan': (country == 'PK') if country else None, 'encrypted_at_rest': enc},
        # The organisation's own classification is never overwritten by a run.
        create_defaults={'name': resource.name[:255], 'kind': KIND.get(resource.type, 'other'),
                         'region': resource.region, 'provider': provider, 'country': country,
                         'in_pakistan': (country == 'PK') if country else None, 'encrypted_at_rest': enc},
    )


def _fail(integration: Integration, run: ConnectorRun, exc: BaseException, final: bool) -> None:
    message = safe_message(exc, integration)
    now = timezone.now()
    run.status, run.error, run.finished_at = 'error', message, now
    run.save(update_fields=['status', 'error', 'finished_at'])
    integration.last_error = message
    integration.consecutive_failures += 1
    fields = ['last_run_at', 'last_error', 'consecutive_failures', 'updated_at']
    if final or not isinstance(exc, TransientConnectorError):
        integration.status = 'error'
        fields.append('status')
    integration.save(update_fields=fields)
    # Only identifiers and the scrubbed message: never the credential or the exception's own text.
    logger.warning('Connector run failed', extra={'integration_id': str(integration.pk), 'type': integration.type,
                                                  'error_class': type(exc).__name__, 'error': message})
    if integration.status == 'error':
        from apps.privacy_ops import system_alerts

        system_alerts.scan(integration.tenant)


def run(integration: Integration, *, trigger: str = 'schedule', final: bool = True, connector=None) -> ConnectorRun:
    """Run one integration now. Re-raises TransientConnectorError (for Celery's retry); other errors are recorded."""
    tenant = integration.tenant
    run_row = ConnectorRun.objects.create(tenant=tenant, integration=integration, trigger=trigger)
    integration.last_run_at = timezone.now()
    try:
        raw = (connector or get_connector(integration)).collect()
    except TransientConnectorError as exc:
        _fail(integration, run_row, exc, final)
        raise
    except Exception as exc:  # recorded for the user; a bug in a connector must not crash the scheduler
        _fail(integration, run_row, exc, True)
        return run_row

    seen: set[str] = set()
    stored: list[Resource] = []
    for item in raw:
        norm = CanonicalNormalizer.normalize(item)
        seen.add(norm['external_id'])
        stored.append(ingest.store(
            tenant, type_=norm['type'], external_id=norm['external_id'], name=norm['name'], state=norm['state_json'],
            integration=integration, region=norm['region'] or '', owner_user_id=(norm['owner_user_id'] or '')[:100],
            tags=norm['tags'],
        ))
    # Evaluate after every resource is stored: T-IDP-ADMIN-COUNT counts across the whole directory.
    counts = {'resources': len(stored), 'pass': 0, 'fail': 0, 'needs_evidence': 0,  # nosec B105 - counts
              'not_applicable': 0}
    for resource in stored:
        if resource.type in KIND:
            _sync_data_store(tenant, resource, item_provider(resource, integration))
        for result in ingest.evaluate(tenant, resource, codes=TESTS_BY_TYPE.get(resource.type, ())):
            counts[result.status] = counts.get(result.status, 0) + 1
    gone = Resource.objects.for_tenant(tenant).filter(integration=integration).exclude(external_id__in=seen)
    for resource in list(gone):
        ingest.withdraw(tenant, external_id=resource.external_id, codes=TESTS_BY_TYPE.get(resource.type, ()),
                        reason='No longer reported by the connector.')
        counts['removed'] = counts.get('removed', 0) + 1
    ingest.reevaluate_current(tenant)

    now = timezone.now()
    run_row.status, run_row.finished_at, run_row.raw_json, run_row.summary_json = 'success', now, raw, counts
    run_row.save(update_fields=['status', 'finished_at', 'raw_json', 'summary_json'])
    integration.status, integration.last_error, integration.consecutive_failures = 'active', '', 0
    integration.last_sync_at = now
    integration.save(update_fields=['status', 'last_error', 'consecutive_failures', 'last_sync_at', 'last_run_at',
                                    'updated_at'])
    from apps.privacy_ops import system_alerts

    system_alerts.scan(tenant)  # pass -> fail alerts
    logger.info('Connector run finished', extra={'integration_id': str(integration.pk), 'type': integration.type,
                                                 'summary': counts})
    return run_row


def item_provider(resource: Resource, integration: Integration) -> str:
    return (resource.state_json or {}).get('provider') or integration.type
