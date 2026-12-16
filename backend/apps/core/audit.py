"""
Audit log helper (BUILD_SPEC Sections 2 and 13.6).

Every create, update, delete, login, download, export, permission denial
and settings change is written with :func:`record`. Entries are append-only.
"""
from __future__ import annotations

import logging
from typing import Any

from . import rls
from .logfilters import redact

logger = logging.getLogger('pakcomply.audit')


def client_ip(request) -> str | None:
    """The client address. Behind a proxy, configure it to set REMOTE_ADDR."""
    if request is None:
        return None
    return request.META.get('REMOTE_ADDR') or None


def record(
    request,
    action: str,
    *,
    obj: Any = None,
    object_type: str = '',
    object_id: str = '',
    tenant: Any = None,
    actor: Any = None,
    details: dict | None = None,
):
    """Write one audit entry. Never raises: an audit failure is logged instead."""
    from apps.tenancy.models import AuditLog

    user = getattr(request, 'user', None) if request is not None else None
    if actor is None and user is not None and user.is_authenticated:
        actor = user
    if tenant is None:
        tenant = getattr(actor, 'tenant', None) if actor is not None else None
    if obj is not None:
        object_type = object_type or obj._meta.label
        object_id = object_id or str(obj.pk)

    entry = AuditLog(
        tenant=tenant,
        actor=actor,
        action=action,
        object_type=object_type or '-',
        object_id=object_id or '-',
        ip=client_ip(request),
        user_agent=(request.META.get('HTTP_USER_AGENT', '')[:255] if request is not None else ''),
        request_id=getattr(request, 'request_id', '') if request is not None else '',
        details=redact(details or {}),
    )
    try:
        # Pre-login events are written with the tenant they belong to (or none).
        with rls.tenant_scope(tenant) if tenant is not None else rls.rls_bypass():
            entry.save()
    except Exception:  # noqa: BLE001 - auditing must never break the request
        logger.exception('Could not write audit entry for action %s', action)
        return None
    return entry
