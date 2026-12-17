"""
PostgreSQL row-level security (BUILD_SPEC Sections 2 and 13.2).

Defence in depth: views already filter every query by tenant
(``TenantManager.for_tenant``). On PostgreSQL, every table that has a
``tenant_id`` column also gets a row-level security policy, so a query that
forgets the filter still cannot read or write another tenant's rows.

Two per-connection settings drive the policies:

* ``app.tenant_id``  - the tenant the current request acts for.
* ``app.bypass_rls`` - ``'on'`` only for trusted maintenance code:
  migrations, management commands that work across tenants, and the
  Django admin for superusers.

``TenantRLSMiddleware`` sets both for every HTTP request and restores them
afterwards. Outside a request, use :func:`tenant_scope` or
:func:`rls_bypass`.

Append-only tables (audit log, evidence) also get a trigger that refuses
UPDATE and DELETE unless ``app.allow_purge`` is ``'on'``; only tenant
deletion (BUILD_SPEC Section 13.9) sets it.

On SQLite every function here is a no-op.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from django.core.exceptions import FieldDoesNotExist
from django.db import connections

logger = logging.getLogger(__name__)

POLICY_NAME = 'pakcomply_tenant_isolation'
TENANT_SETTING = 'app.tenant_id'
BYPASS_SETTING = 'app.bypass_rls'
PURGE_SETTING = 'app.allow_purge'

# Tables whose rows are never updated or deleted in normal operation.
APPEND_ONLY_TABLES = ('tenancy_auditlog', 'evidence_evidence', 'compliance_policyacceptance')

# Tables with a tenant column that must stay readable before login.
# tenancy_user: login looks a user up by email before the tenant is known.
RLS_EXEMPT_TABLES = frozenset({'tenancy_user'})

_BYPASS = f"coalesce(current_setting('{BYPASS_SETTING}', true), '') = 'on'"
_MATCH = f"tenant_id::text = coalesce(current_setting('{TENANT_SETTING}', true), '')"


def is_postgres(using: str = 'default') -> bool:
    return connections[using].vendor == 'postgresql'


def _set(name: str, value: str, using: str = 'default') -> None:
    with connections[using].cursor() as cursor:
        cursor.execute('SELECT set_config(%s, %s, false)', [name, value])


def _get(name: str, using: str = 'default') -> str:
    with connections[using].cursor() as cursor:
        cursor.execute('SELECT coalesce(current_setting(%s, true), %s)', [name, ''])
        return cursor.fetchone()[0]


def get_state(using: str = 'default') -> tuple[str, str]:
    """Current (tenant_id, bypass) settings; ('', '') on SQLite."""
    if not is_postgres(using):
        return '', ''
    return _get(TENANT_SETTING, using), _get(BYPASS_SETTING, using)


def set_state(tenant_id: str, bypass: bool | str, using: str = 'default') -> None:
    if not is_postgres(using):
        return
    if isinstance(bypass, bool):
        bypass = 'on' if bypass else 'off'
    _set(TENANT_SETTING, tenant_id or '', using)
    _set(BYPASS_SETTING, bypass or 'off', using)


@contextmanager
def tenant_scope(tenant, using: str = 'default') -> Iterator[None]:
    """Run the block as ``tenant``: only its rows are visible."""
    previous = get_state(using)
    tenant_id = str(getattr(tenant, 'pk', tenant) or '')
    set_state(tenant_id, False, using)
    try:
        yield
    finally:
        set_state(previous[0], previous[1], using)


@contextmanager
def rls_bypass(using: str = 'default') -> Iterator[None]:
    """Run trusted maintenance code across tenants."""
    previous = get_state(using)
    set_state(previous[0], True, using)
    try:
        yield
    finally:
        set_state(previous[0], previous[1], using)


@contextmanager
def allow_purge(using: str = 'default') -> Iterator[None]:
    """Allow deleting append-only rows (tenant deletion only)."""
    if not is_postgres(using):
        yield
        return
    _set(PURGE_SETTING, 'on', using)
    try:
        yield
    finally:
        _set(PURGE_SETTING, 'off', using)


def tenant_tables() -> list[tuple[str, bool]]:
    """(table name, tenant column nullable) for every model with a tenant FK."""
    from django.apps import apps

    tables = []
    for model in apps.get_models():
        meta = model._meta
        if meta.proxy or not meta.managed:
            continue
        try:
            field = meta.get_field('tenant')
        except FieldDoesNotExist:
            continue  # the model has no tenant column
        if not getattr(field, 'remote_field', None):
            continue
        if meta.db_table in RLS_EXEMPT_TABLES:
            continue
        tables.append((meta.db_table, bool(field.null)))
    return sorted(set(tables))


def _policy_sql(table: str, nullable: bool, quote) -> list[str]:
    qt = quote(table)
    if table == 'tenancy_auditlog':
        # Tenants read only their own entries; pre-login events (tenant NULL)
        # can be written but are visible only to maintenance code.
        using = f'{_BYPASS} OR {_MATCH}'
        check = f'{_BYPASS} OR tenant_id IS NULL OR {_MATCH}'
    elif nullable:
        # Global rows (tenant NULL), such as the shared rulebook, are readable
        # by every tenant but writable only by maintenance code.
        using = f'{_BYPASS} OR tenant_id IS NULL OR {_MATCH}'
        check = f'{_BYPASS} OR {_MATCH}'
    else:
        using = f'{_BYPASS} OR {_MATCH}'
        check = using
    return [
        f'ALTER TABLE {qt} ENABLE ROW LEVEL SECURITY',
        f'ALTER TABLE {qt} FORCE ROW LEVEL SECURITY',
        f'DROP POLICY IF EXISTS {POLICY_NAME} ON {qt}',
        f'CREATE POLICY {POLICY_NAME} ON {qt} USING ({using}) WITH CHECK ({check})',
    ]


_APPEND_ONLY_FUNCTION = f"""
CREATE OR REPLACE FUNCTION pakcomply_block_append_only() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' AND coalesce(current_setting('{PURGE_SETTING}', true), '') = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'pakcomply: rows in % are append-only', TG_TABLE_NAME
        USING ERRCODE = 'insufficient_privilege';
END
$$ LANGUAGE plpgsql
"""


def apply_database_protections(using: str = 'default') -> None:
    """Create or refresh RLS policies and append-only triggers. Idempotent."""
    if not is_postgres(using):
        return
    quote = connections[using].ops.quote_name
    statements: list[str] = []
    for table, nullable in tenant_tables():
        statements.extend(_policy_sql(table, nullable, quote))
    statements.append(_APPEND_ONLY_FUNCTION)
    for table in APPEND_ONLY_TABLES:
        qt = quote(table)
        statements.append(f'DROP TRIGGER IF EXISTS pakcomply_append_only ON {qt}')
        statements.append(
            f'CREATE TRIGGER pakcomply_append_only BEFORE UPDATE OR DELETE ON {qt} '
            'FOR EACH ROW EXECUTE FUNCTION pakcomply_block_append_only()'
        )
    with connections[using].cursor() as cursor:
        for sql in statements:
            cursor.execute(sql)
    logger.info('Row-level security applied to %d tables.', len(tenant_tables()))


def on_pre_migrate(sender, using='default', **kwargs) -> None:
    """Migrations are maintenance code: let them see every row."""
    if is_postgres(using):
        set_state('', True, using)


def on_post_migrate(sender, using='default', **kwargs) -> None:
    apply_database_protections(using)


def role_bypasses_rls(using: str = 'default') -> bool:
    """True when the database role ignores row-level security (superuser or BYPASSRLS)."""
    if not is_postgres(using):
        return False
    with connections[using].cursor() as cursor:
        cursor.execute('SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user')
        row = cursor.fetchone()
    return bool(row and row[0])


def check_database_role(app_configs=None, **kwargs):
    """``manage.py check --deploy``: the app must not connect as a role that skips RLS."""
    from django.core.checks import Warning as CheckWarning
    from django.db import DatabaseError

    try:
        bypasses = role_bypasses_rls()
    except DatabaseError:
        return []  # No database to inspect (for example, building an image).
    if bypasses:
        return [CheckWarning(
            'The database user is a superuser or has BYPASSRLS, so row-level security does not apply.',
            hint='Connect as a role created with NOSUPERUSER NOBYPASSRLS (see deploy/postgres/init-app-role.sh).',
            id='pakcomply.W001',
        )]
    return []
