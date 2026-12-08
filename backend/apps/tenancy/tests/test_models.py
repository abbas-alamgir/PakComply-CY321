from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.compliance.models import Task
from apps.core.testing import make_full_scope_tenant, make_minimal_tenant, make_user
from apps.tenancy.models import AuditLog


class TenantModelTests(TestCase):
    def setUp(self):
        self.tenant_a = make_full_scope_tenant()
        self.tenant_b = make_minimal_tenant()

    def test_tenant_creation_and_scoping_flags(self):
        self.assertEqual(self.tenant_a.name, "Indus Logistics Pvt Ltd")
        self.assertTrue(self.tenant_a.significant_flag)
        self.assertTrue(self.tenant_a.handles_children)
        self.assertFalse(self.tenant_b.handles_children)
        self.assertEqual(str(self.tenant_a), "Indus Logistics Pvt Ltd (both)")

    def test_tenant_data_isolation(self):
        task_a = Task.objects.create(tenant=self.tenant_a, title="Tenant A Task")
        task_b = Task.objects.create(tenant=self.tenant_b, title="Tenant B Task")

        tenant_a_tasks = Task.objects.for_tenant(self.tenant_a)
        tenant_b_tasks = Task.objects.for_tenant(self.tenant_b)

        self.assertIn(task_a, tenant_a_tasks)
        self.assertNotIn(task_b, tenant_a_tasks)

        self.assertIn(task_b, tenant_b_tasks)
        self.assertNotIn(task_a, tenant_b_tasks)

        # None tenant returns empty
        self.assertEqual(Task.objects.for_tenant(None).count(), 0)


class UserModelTests(TestCase):
    def setUp(self):
        self.tenant = make_full_scope_tenant()
        self.user_admin = make_user(self.tenant, "lead_admin", "admin")
        self.user_auditor = make_user(self.tenant, "auditor_external", "auditor")
        self.user_engineer = make_user(self.tenant, "it_engineer", "engineer")

    def test_user_roles_and_properties(self):
        self.assertTrue(self.user_admin.is_compliance_lead)
        self.assertFalse(self.user_admin.is_auditor)
        self.assertTrue(self.user_auditor.is_auditor)
        self.assertFalse(self.user_auditor.is_compliance_lead)
        self.assertTrue(self.user_engineer.is_it_staff)
        self.assertEqual(self.user_admin.tenant, self.tenant)


class AuditLogModelTests(TestCase):
    def setUp(self):
        self.tenant = make_full_scope_tenant()
        self.user_admin = make_user(self.tenant, "lead_admin", "admin")

    def test_audit_log_append_only(self):
        log = AuditLog.objects.create(
            tenant=self.tenant,
            actor=self.user_admin,
            action="EXPORT",
            object_type="AuditEngagement",
            object_id="eng-2026-01",
            ip="192.168.1.50",
            details={"format": "PDF"},
        )

        with self.assertRaises(ValidationError):
            log.delete()

        with self.assertRaises(ValidationError):
            log.action = "TAMPERED_ACTION"
            log.save()
