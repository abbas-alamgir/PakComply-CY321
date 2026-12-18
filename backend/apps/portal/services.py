"""
Tenant export and deletion (BUILD_SPEC 13.9) and the public trust page payload.

Export: one JSON and one CSV file for every table that carries a tenant
column, users included. Secret columns (passwords, MFA secrets, token and
code hashes, encrypted credentials) are never exported.

Deletion: an admin schedules it; ``purge_due`` runs daily. Evidence under
legal retention is kept until ``retention_until`` (with the few rows it
points to); everything else goes. When no retained evidence is left the
organisation row itself is deleted. Each step is written to the audit log.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import timedelta

from django.apps import apps
from django.core.exceptions import FieldDoesNotExist
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import ProtectedError, RestrictedError
from django.utils import timezone

from apps.core import audit, rls

DELETION_DAYS = 30
SECRET_FIELD = re.compile(r'password|secret|token|credential|_enc$|recovery|code_hash|key_hash')


def tenant_models() -> list:
    """Every concrete model with a foreign key named ``tenant`` (the Tenant table itself excluded)."""
    found = []
    for model in apps.get_models():
        meta = model._meta
        if meta.proxy or not meta.managed:
            continue
        try:
            field = meta.get_field('tenant')
        except FieldDoesNotExist:
            continue
        if getattr(field, 'remote_field', None):
            found.append(model)
    return sorted(found, key=lambda m: m._meta.db_table)


def _columns(model) -> list:
    return [f for f in model._meta.concrete_fields if not SECRET_FIELD.search(f.attname)]


def _cell(value) -> str:
    text = '' if value is None else (json.dumps(value, cls=DjangoJSONEncoder)
                                     if isinstance(value, (dict, list)) else str(value))
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def _manager(model):
    return getattr(model, 'all_objects', None) or model._default_manager


def build_export(tenant) -> bytes:
    """A zip with json/<table>.json and csv/<table>.csv for every tenant table."""
    from apps.tenancy.models import Tenant

    buf = io.BytesIO()
    with rls.tenant_scope(tenant), zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        org = Tenant.objects.filter(pk=tenant.pk).values()[0]
        zf.writestr('json/tenancy_tenant.json', json.dumps([org], cls=DjangoJSONEncoder, indent=1))
        tables = ['tenancy_tenant']
        for model in tenant_models():
            cols = _columns(model)
            names = [f.attname for f in cols]
            rows = list(_manager(model).filter(tenant_id=tenant.pk).values_list(*names))
            table = model._meta.db_table
            zf.writestr(f'json/{table}.json',
                        json.dumps([dict(zip(names, r, strict=True)) for r in rows], cls=DjangoJSONEncoder,
                                   indent=1))
            text = io.StringIO()
            writer = csv.writer(text)
            writer.writerow(names)
            writer.writerows([[_cell(v) for v in r] for r in rows])
            zf.writestr(f'csv/{table}.csv', text.getvalue())
            tables.append(table)
        zf.writestr('manifest.json', json.dumps({
            'organisation': tenant.name, 'exported_at': timezone.now().isoformat(), 'tables': tables,
            'note': 'Passwords, MFA secrets, tokens and connector credentials are never exported.',
        }, indent=1))
    return buf.getvalue()


# --- Deletion -------------------------------------------------------------------

def schedule_deletion(tenant, user, request=None):
    from .models import TenantDeletion
    deletion, _ = TenantDeletion.all_objects.update_or_create(
        tenant=tenant, defaults={'requested_by': user, 'purged_at': None,
                                 'scheduled_for': timezone.now() + timedelta(days=DELETION_DAYS)})
    audit.record(request, 'tenant_deletion_scheduled', obj=deletion, tenant=tenant,
                 details={'scheduled_for': deletion.scheduled_for.isoformat()})
    return deletion


def cancel_deletion(tenant, request=None) -> bool:
    from .models import TenantDeletion
    deleted, _ = TenantDeletion.all_objects.filter(tenant=tenant, purged_at__isnull=True).delete()
    if deleted:
        audit.record(request, 'tenant_deletion_cancelled', object_type='tenant', object_id=str(tenant.pk),
                     tenant=tenant)
    return bool(deleted)


def _delete_rows(model, qs) -> int:
    """Delete what can go; rows that retained evidence still needs are kept."""
    try:
        with transaction.atomic():
            return qs.delete()[0]
    except (ProtectedError, RestrictedError):
        removed = 0
        for obj in qs.iterator():
            try:
                with transaction.atomic():
                    removed += _manager(model).filter(pk=obj.pk).delete()[0]
            except (ProtectedError, RestrictedError):
                continue
        return removed


def purge_tenant(tenant, now=None) -> str:
    """Returns 'deleted' (organisation row gone) or 'retained' (only retained evidence left)."""
    from apps.evidence.models import Evidence
    from apps.tenancy.models import AuditLog, Tenant, User

    now = now or timezone.now()
    tenant_id, name = tenant.pk, tenant.name
    with rls.rls_bypass(), rls.allow_purge():
        expired = Evidence.all_objects.filter(tenant=tenant).exclude(retention_until__gt=now)
        for ev in expired.exclude(file=''):
            ev.file.delete(save=False)
        expired.delete()
        if not Evidence.all_objects.filter(tenant=tenant).exists():
            Tenant.objects.filter(pk=tenant_id).delete()
            audit.record(None, 'tenant_purged', object_type='tenant', object_id=str(tenant_id),
                         details={'organisation': name, 'evidence_retained': 0})
            return 'deleted'
        skip = {Evidence, AuditLog, User, apps.get_model('portal', 'TenantDeletion')}
        for _ in range(3):  # a few passes, because rows depend on each other
            for model in tenant_models():
                if model not in skip:
                    _delete_rows(model, _manager(model).filter(tenant_id=tenant_id))
        for user in User.objects.filter(tenant_id=tenant_id):
            user.username = user.email = f'deleted-{user.pk.hex}@deleted.invalid'
            user.name, user.first_name, user.last_name = '', '', ''
            user.is_active, user.status, user.mfa_enabled = False, 'inactive', False
            user.mfa_secret_enc, user.mfa_recovery_codes = '', []
            user.set_unusable_password()
            user.save()
        Tenant.objects.filter(pk=tenant_id).update(settings_json={}, hosting_notes='')
        kept = Evidence.all_objects.filter(tenant=tenant).count()
        apps.get_model('portal', 'TenantDeletion').all_objects.filter(tenant_id=tenant_id).update(purged_at=now)
        audit.record(None, 'tenant_purged', object_type='tenant', object_id=str(tenant_id), tenant=tenant,
                     details={'organisation': name, 'evidence_retained': kept})
    return 'retained'


def purge_due(now=None) -> dict:
    """Run every due deletion; also finishes earlier ones once their retained evidence has expired."""
    from .models import TenantDeletion
    now = now or timezone.now()
    out = {}
    with rls.rls_bypass():
        due = list(TenantDeletion.all_objects.select_related('tenant').filter(scheduled_for__lte=now))
    for deletion in due:
        out[str(deletion.tenant_id)] = purge_tenant(deletion.tenant, now)
    return out


# --- Trust page -----------------------------------------------------------------

PUBLIC_STATUS = {  # nosec B105 - status labels, not passwords
    'pass': 'met', 'fail': 'in_progress', 'partial': 'in_progress', 'needs_evidence': 'in_progress',
                 'pending_commission': 'pending_commission', 'not_applicable': 'not_applicable'}


def public_trust_payload(page) -> dict:
    """Only the published controls, with a coarse status. No evidence, files, people or findings."""
    from apps.compliance import rule_engine
    from apps.compliance.models import Assessment

    tenant = page.tenant
    with rls.tenant_scope(tenant):
        qs = Assessment.objects.for_tenant(tenant.pk)
        latest = qs.filter(findings__isnull=False).distinct().order_by('-started_at').first()
        statuses = rule_engine.requirement_statuses(latest) if latest else {}
        controls = []
        for c in page.published_controls.prefetch_related('requirements').order_by('code'):
            st = rule_engine.control_status([r.id for r in c.requirements.all()], statuses) if statuses else ''
            controls.append({'code': c.code, 'name': c.name, 'type': c.type,
                             'status': PUBLIC_STATUS.get(st, 'not_assessed')})
    return {'organisation': tenant.name, 'headline': page.headline, 'contact_email': page.contact_email,
            'updated_at': page.updated_at, 'assessed_at': latest.updated_at if latest else None,
            'controls': controls,
            'disclaimer': 'Self-reported readiness against the draft Personal Data Protection Bill, 2023. '
                          'Not legal advice and not a certification.'}
