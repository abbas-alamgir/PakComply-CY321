"""
PostgreSQL row-level security and append-only triggers (BUILD_SPEC 13.2).

These run only on PostgreSQL (CI sets DATABASE_URL). On SQLite they are skipped:
the protections are PostgreSQL features.
"""
import unittest

from django.db import DatabaseError, connection, transaction
from django.test import RequestFactory, TestCase

from apps.compliance.models import Framework
from apps.core import rls
from apps.core.middleware import TenantRLSMiddleware
from apps.core.testing import make_member, make_minimal_tenant
from apps.integrations.models import Integration
from apps.tenancy.models import AuditLog

requires_postgres = unittest.skipUnless(connection.vendor == 'postgresql', 'Row-level security needs PostgreSQL')


@requires_postgres
class DatabaseRoleTests(TestCase):
    def test_connection_role_is_subject_to_rls(self):
        # Superusers and BYPASSRLS roles skip every policy, which would make the
        # isolation tests below meaningless. CI connects as a plain role.
        self.assertFalse(
            rls.role_bypasses_rls(),
            'Run the tests as a NOSUPERUSER NOBYPASSRLS role (deploy/postgres/init-app-role.sh).',
        )


@requires_postgres
class RowLevelSecurityTests(TestCase):
    def setUp(self):
        with rls.rls_bypass():
            self.tenant_a = make_minimal_tenant(name='Alpha')
            self.tenant_b = make_minimal_tenant(name='Beta')
            self.int_a = Integration.objects.create(tenant=self.tenant_a, type='aws')
            self.int_b = Integration.objects.create(tenant=self.tenant_b, type='aws')

    def test_every_tenant_table_has_forced_rls(self):
        with connection.cursor() as cursor:
            for table, _nullable in rls.tenant_tables():
                cursor.execute(
                    'SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s', [table])
                self.assertEqual(cursor.fetchone(), (True, True), table)

    def test_unfiltered_query_sees_only_the_current_tenant(self):
        with rls.tenant_scope(self.tenant_a):
            self.assertEqual(set(Integration.objects.values_list('pk', flat=True)), {self.int_a.pk})
        with rls.tenant_scope(self.tenant_b):
            self.assertEqual(set(Integration.objects.values_list('pk', flat=True)), {self.int_b.pk})

    def test_no_tenant_context_sees_nothing(self):
        rls.set_state('', False)
        try:
            self.assertEqual(Integration.objects.count(), 0)
        finally:
            rls.set_state('', True)

    def test_cannot_write_rows_for_another_tenant(self):
        with rls.tenant_scope(self.tenant_a):
            with self.assertRaises(DatabaseError), transaction.atomic():
                Integration.objects.create(tenant=self.tenant_b, type='google_workspace')
            updated = Integration.objects.filter(pk=self.int_b.pk).update(last_error='tampered')
            self.assertEqual(updated, 0)
            deleted, _ = Integration.objects.filter(pk=self.int_b.pk).delete()
            self.assertEqual(deleted, 0)
        self.int_b.refresh_from_db()
        self.assertEqual(self.int_b.last_error, '')

    def test_global_rows_are_shared_but_tenant_rows_are_not(self):
        with rls.rls_bypass():
            Framework.objects.create(code='PDPB-T', name='Global', version='1')
            Framework.objects.create(code='PRIVATE-B', name='B only', version='1', tenant=self.tenant_b)
        with rls.tenant_scope(self.tenant_a):
            codes = set(Framework.objects.values_list('code', flat=True))
        self.assertIn('PDPB-T', codes)
        self.assertNotIn('PRIVATE-B', codes)

    def test_middleware_sets_and_restores_the_tenant(self):
        user = make_member(self.tenant_a, 'engineer')
        seen = {}

        def view(request):
            seen['state'] = rls.get_state()
            return None

        request = RequestFactory().get('/api/v1/org')
        request.user = user
        before = rls.get_state()
        TenantRLSMiddleware(view)(request)
        self.assertEqual(seen['state'], (str(self.tenant_a.pk), 'off'))
        self.assertEqual(rls.get_state(), before)


@requires_postgres
class AppendOnlyTriggerTests(TestCase):
    def setUp(self):
        self.tenant = make_minimal_tenant()
        self.entry = AuditLog.objects.create(tenant=self.tenant, action='test', object_type='x', object_id='1')

    def test_audit_rows_cannot_be_updated_or_deleted_in_sql(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            AuditLog.objects.filter(pk=self.entry.pk).update(action='rewritten')
        with self.assertRaises(DatabaseError), transaction.atomic():
            AuditLog.objects.filter(pk=self.entry.pk)._raw_delete(connection.alias)

    def test_purge_allows_deletion_for_tenant_removal(self):
        with rls.allow_purge():
            AuditLog.objects.filter(pk=self.entry.pk)._raw_delete(connection.alias)
        self.assertFalse(AuditLog.all_objects.filter(pk=self.entry.pk).exists())


class MigrationHookTests(TestCase):
    """Runs on every database: without a models module Django never calls core's hooks."""

    def test_core_receives_migrate_signals(self):
        from django.apps import apps
        self.assertIsNotNone(apps.get_app_config('core').models_module)

    def test_post_migrate_applies_protections(self):
        from unittest import mock

        from django.core.management import call_command
        with mock.patch.object(rls, 'apply_database_protections') as apply:
            call_command('migrate', verbosity=0)
        apply.assert_called()
