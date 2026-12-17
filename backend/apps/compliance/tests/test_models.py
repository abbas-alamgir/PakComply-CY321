from django.test import TestCase

from apps.compliance.models import Control, Requirement, Task, TestDefinition, TestResult
from apps.core.testing import (
    make_full_scope_tenant,
    make_minimal_tenant,
    make_pdpb_framework,
    make_user,
)


class RequirementScopingTests(TestCase):
    def setUp(self):
        self.tenant_a = make_full_scope_tenant()
        self.tenant_b = make_minimal_tenant()
        self.framework = make_pdpb_framework()

    def test_requirement_applicability_scoping(self):
        req_children = Requirement.objects.create(
            id="R-14.1",
            framework=self.framework,
            ref="s.14(1)",
            section="s.14",
            title="Children's Data Safeguard",
            plain_text="Protect child data",
            applies_to="both",
            condition_expr="handles_children == True",
            area="children",
            severity="high",
        )
        # Tenant A handles children -> in scope; Tenant B does not -> out of scope
        self.assertTrue(req_children.is_applicable_to_tenant(self.tenant_a))
        self.assertFalse(req_children.is_applicable_to_tenant(self.tenant_b))

        req_processor = Requirement.objects.create(
            id="R-9.4",
            framework=self.framework,
            ref="s.9(4)",
            section="s.9",
            title="Independent Processor Liability",
            plain_text="Processors are independently liable for security",
            applies_to="processor",
            area="security",
            severity="high",
        )
        # Tenant A is 'both' -> applicable; Tenant B is 'controller' only -> not applicable
        self.assertTrue(req_processor.is_applicable_to_tenant(self.tenant_a))
        self.assertFalse(req_processor.is_applicable_to_tenant(self.tenant_b))


class ControlAndTaskTests(TestCase):
    def setUp(self):
        self.tenant = make_full_scope_tenant()
        self.framework = make_pdpb_framework()
        self.user_admin = make_user(self.tenant, "lead_admin", "admin")
        self.user_engineer = make_user(self.tenant, "it_engineer", "engineer")

    def test_control_and_requirement_mapping(self):
        req = Requirement.objects.create(
            id="R-13.1",
            framework=self.framework,
            ref="s.13(1)",
            section="s.13",
            title="72-hour Breach Notice",
            plain_text="Notify within 72 hours",
            applies_to="both",
            deadline_spec="72h",
            area="breach",
            severity="high",
        )
        control = Control.objects.create(
            tenant=self.tenant,
            code="C-BREACH-01",
            name="Incident Response & Breach Procedure",
            type="process",
            owner=self.user_admin,
            status="needs_evidence",
        )
        control.requirements.add(req)

        self.assertIn(req, control.requirements.all())
        self.assertIn(control, req.controls.all())

    def test_test_definition_and_results_across_states(self):
        test_def = TestDefinition.objects.create(
            code="T-TEST-ALL-STATES",
            name="Test State Verification",
            kind="config",
            target_type="DataStore",
            logic_ref="pakcomply.tests.dummy",
            schedule="hourly",
            severity="high",
        )

        statuses = ["pass", "fail", "needs_evidence", "not_applicable", "snoozed"]
        for status in statuses:
            res = TestResult.objects.create(
                tenant=self.tenant,
                test=test_def,
                resource_id=f"db-cluster-{status}",
                status=status,
                detail_json={"info": f"Evaluation completed with status {status}"},
            )
            self.assertEqual(res.status, status)

        self.assertEqual(TestResult.objects.for_tenant(self.tenant).count(), 5)

    def test_task_creation_and_assignment(self):
        task = Task.objects.create(
            tenant=self.tenant,
            source_type="test_result",
            source_id="T-XB-01",
            title="Remediate DB Location to Pakistan",
            description="Move DB instance from us-east-1 to local infrastructure",
            assignee=self.user_engineer,
            status="open",
            priority="high",
        )
        self.assertEqual(task.status, "open")
        self.assertEqual(task.assignee, self.user_engineer)
