"""Auditor grant checks used by IsTenantMember and the assessment views."""
from __future__ import annotations

from django.conf import settings

AUDITOR = 'auditor'


def active_grants(user):
    from .models import AuditorGrant
    return AuditorGrant.all_objects.filter(AuditorGrant.active_q(), user=user, tenant_id=user.tenant_id)


def auditor_blocked(user) -> bool:
    """True for an auditor with no grant that is active right now."""
    if getattr(user, 'role', None) != AUDITOR or not getattr(settings, 'AUDITOR_GRANTS_REQUIRED', True):
        return False
    return not active_grants(user).exists()


def allowed_assessment_ids(user) -> set[str] | None:
    """None means every assessment; otherwise the IDs the auditor's active grants cover."""
    if getattr(user, 'role', None) != AUDITOR or not getattr(settings, 'AUDITOR_GRANTS_REQUIRED', True):
        return None
    ids: set[str] = set()
    for grant in active_grants(user):
        if grant.is_all:
            return None
        ids.update(str(x) for x in grant.scope or [])
    return ids


def scope_assessments(user, qs):
    ids = allowed_assessment_ids(user)
    return qs if ids is None else qs.filter(pk__in=ids)
