import hashlib
import json
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from .models import (
    Tenant,
    User,
    AuditLog,
    Framework,
    Requirement,
    Control,
    TestDefinition,
    TestResult,
    Task,
    Evidence,
    Integration,
    Resource,
    ResourceSnapshot,
    Person,
    Device,
    DataStore,
)
from .connectors import (
    CloudProviderConnector,
    IdentityProviderConnector,
    DeviceAgentConnector,
)
from .normalizer import CanonicalNormalizer
from .engine import TestEngine, seed_test_definitions


class ModelUnitTests(TestCase):
    def setUp(self):
        # Setup two distinct tenants for isolation testing
        self.tenant_a = Tenant.objects.create(
            name="Indus Logistics Pvt Ltd",
            role="both",
            significant_flag=True,
            handles_children=True,
            handles_sensitive=True,
            handles_critical=True,
            sends_data_abroad=True,
            uses_automated_decisions=True,
            processes_biometric_data=True,
            hosting_region="pk",
        )

        self.tenant_b = Tenant.objects.create(
            name="Karachi Tech Hub",
            role="controller",
            significant_flag=False,
            handles_children=False,
            handles_sensitive=False,
            handles_critical=False,
            sends_data_abroad=False,
            uses_automated_decisions=False,
            processes_biometric_data=False,
            hosting_region="pk",
        )

        # Setup users for tenant A
        self.user_admin = User.objects.create_user(
            username="lead_admin",
            email="lead@indus.pk",
            password="securePassword123!",
            tenant=self.tenant_a,
            role="admin",
            name="Compliance Lead",
        )

        self.user_auditor = User.objects.create_user(
            username="auditor_external",
            email="auditor@firm.pk",
            password="securePassword123!",
            tenant=self.tenant_a,
            role="auditor",
            name="External Auditor",
        )

        self.user_engineer = User.objects.create_user(
            username="it_engineer",
            email="engineer@indus.pk",
            password="securePassword123!",
            tenant=self.tenant_a,
            role="engineer",
            name="IT Staff",
        )

        # Global framework
        self.framework = Framework.objects.create(
            code="pdpb-2023",
            name="Pakistan Personal Data Protection Bill",
            version="2023 Draft",
            status="draft",
            source_url="https://moitt.gov.pk/pdpb2023",
        )

    def test_tenant_creation_and_scoping_flags(self):
        self.assertEqual(self.tenant_a.name, "Indus Logistics Pvt Ltd")
        self.assertTrue(self.tenant_a.significant_flag)
        self.assertTrue(self.tenant_a.handles_children)
        self.assertFalse(self.tenant_b.handles_children)
        self.assertEqual(str(self.tenant_a), "Indus Logistics Pvt Ltd (both)")

    def test_user_roles_and_properties(self):
        self.assertTrue(self.user_admin.is_compliance_lead)
        self.assertFalse(self.user_admin.is_auditor)
        self.assertTrue(self.user_auditor.is_auditor)
        self.assertFalse(self.user_auditor.is_compliance_lead)
        self.assertTrue(self.user_engineer.is_it_staff)
        self.assertEqual(self.user_admin.tenant, self.tenant_a)

    def test_requirement_applicability_scoping(self):
        # Requirement for children only
        req_children = Requirement.objects.create(
            id="R-14.1",
            framework=self.framework,
            ref="s.14(1)",
            section="s.14",
            title="Children's Data Safeguard",
            summary="Protect child data",
            applies_to="both",
            condition_expr="handles_children == True",
            area="children",
            severity="high",
        )

        # Tenant A handles children -> in scope
        self.assertTrue(req_children.is_applicable_to_tenant(self.tenant_a))
        # Tenant B does not handle children -> out of scope
        self.assertFalse(req_children.is_applicable_to_tenant(self.tenant_b))

        # Processor-only requirement
        req_processor = Requirement.objects.create(
            id="R-9.4",
            framework=self.framework,
            ref="s.9(4)",
            section="s.9",
            title="Independent Processor Liability",
            summary="Processors are independently liable for security",
            applies_to="processor",
            area="security",
            severity="high",
        )
        # Tenant A is 'both' -> applicable
        self.assertTrue(req_processor.is_applicable_to_tenant(self.tenant_a))
        # Tenant B is 'controller' only -> not applicable
        self.assertFalse(req_processor.is_applicable_to_tenant(self.tenant_b))

    def test_control_and_requirement_mapping(self):
        req = Requirement.objects.create(
            id="R-13.1",
            framework=self.framework,
            ref="s.13(1)",
            section="s.13",
            title="72-hour Breach Notice",
            summary="Notify within 72 hours",
            applies_to="both",
            deadline_spec="72h",
            area="breach",
            severity="high",
        )

        control = Control.objects.create(
            tenant=self.tenant_a,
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

        statuses = ["pass", "fail", "needs_data", "not_applicable", "snoozed"]
        for status in statuses:
            res = TestResult.objects.create(
                tenant=self.tenant_a,
                test=test_def,
                resource_id=f"db-cluster-{status}",
                status=status,
                detail_json={"info": f"Evaluation completed with status {status}"},
            )
            self.assertEqual(res.status, status)

        self.assertEqual(TestResult.objects.for_tenant(self.tenant_a).count(), 5)

    def test_task_creation_and_assignment(self):
        task = Task.objects.create(
            tenant=self.tenant_a,
            source_type="test_result",
            source_id="T-XB-01",
            title="Remediate DB Location to Pakistan",
            description="Move DB instance from us-east-1 to local infrastructure",
            assignee=self.user_engineer,
            status="todo",
            priority="high",
        )
        self.assertEqual(task.status, "todo")
        self.assertEqual(task.assignee, self.user_engineer)

    def test_evidence_vault_hash_computation_and_immutability(self):
        dummy_content = b"Encrypted Database Configuration Proof 2026"
        expected_hash = hashlib.sha256(dummy_content).hexdigest()
        uploaded_file = SimpleUploadedFile("config_proof.txt", dummy_content, content_type="text/plain")

        evidence = Evidence.objects.create(
            tenant=self.tenant_a,
            file=uploaded_file,
            file_name="config_proof.txt",
            source="upload",
        )

        # Verify automated SHA-256 fingerprinting
        self.assertEqual(evidence.hash, expected_hash)
        self.assertEqual(evidence.file_size, len(dummy_content))

        # Verify immutability: deletion forbidden
        with self.assertRaises(ValidationError):
            evidence.delete()

        # Verify immutability: modification forbidden
        with self.assertRaises(ValidationError):
            evidence.file_name = "tampered_name.txt"
            evidence.save()

    def test_audit_log_append_only(self):
        log = AuditLog.objects.create(
            tenant=self.tenant_a,
            actor=self.user_admin,
            action="EXPORT",
            object_type="AuditEngagement",
            object_id="eng-2026-01",
            ip="192.168.1.50",
            details={"format": "PDF"},
        )

        # Deletion forbidden
        with self.assertRaises(ValidationError):
            log.delete()

        # Update forbidden
        with self.assertRaises(ValidationError):
            log.action = "TAMPERED_ACTION"
            log.save()

    def test_tenant_data_isolation(self):
        # Create Task for Tenant A
        task_a = Task.objects.create(
            tenant=self.tenant_a,
            title="Tenant A Task",
        )
        # Create Task for Tenant B
        task_b = Task.objects.create(
            tenant=self.tenant_b,
            title="Tenant B Task",
        )

        # Strict isolation check
        tenant_a_tasks = Task.objects.for_tenant(self.tenant_a)
        tenant_b_tasks = Task.objects.for_tenant(self.tenant_b)

        self.assertIn(task_a, tenant_a_tasks)
        self.assertNotIn(task_b, tenant_a_tasks)

        self.assertIn(task_b, tenant_b_tasks)
        self.assertNotIn(task_a, tenant_b_tasks)

        # None tenant returns empty
        self.assertEqual(Task.objects.for_tenant(None).count(), 0)


class LayersOneToFourIntegrationTests(TestCase):
    """
    Comprehensive test suite verifying the end-to-end pipeline across:
    Layer 1: Connectors (Cloud, Identity, Device Agent)
    Layer 2: Normalizer (Canonical schema transformation)
    Layer 3: Resource Store & Diff-based Snapshots
    Layer 4: Continuous Automated Test Engine (PDPB s.9 & s.31 checks, tasks, evidence)
    """

    def setUp(self):
        self.tenant = Tenant.objects.create(
            name="Indus Logistics Pvt Ltd",
            role="both",
            significant_flag=True,
            handles_children=True,
            handles_sensitive=True,
            handles_critical=True,
            hosting_region="pk",
        )
        self.integration_aws = Integration.objects.create(
            tenant=self.tenant,
            type="aws",
            credential_ref="AWS_SECRET_KEY",
            status="active",
        )
        self.integration_idp = Integration.objects.create(
            tenant=self.tenant,
            type="google_workspace",
            credential_ref="GOOGLE_ADMIN_KEY",
            status="active",
        )
        self.integration_dev = Integration.objects.create(
            tenant=self.tenant,
            type="device_agent",
            credential_ref="OSQUERY_KEY",
            status="active",
        )

    def test_layer1_connectors_metadata_only(self):
        """Verifies connectors pull configuration metadata only, never raw payload contents."""
        cloud_conn = CloudProviderConnector(self.tenant, self.integration_aws.credential_ref)
        cloud_items = cloud_conn.collect()
        self.assertGreaterEqual(len(cloud_items), 4)

        # Verify credential resolved without storing secrets in DB
        self.assertTrue(cloud_conn.get_credential().startswith("vault_resolved_token"))

        # Verify storage bucket metadata structure
        bucket = next(item for item in cloud_items if item["raw_type"] == "storage_bucket")
        self.assertIn("encrypted", bucket)
        self.assertIn("public_access_blocked", bucket)
        self.assertNotIn("file_contents", bucket)  # Rule: never reads content

        # Verify identity accounts
        idp_conn = IdentityProviderConnector(self.tenant, self.integration_idp.credential_ref)
        idp_items = idp_conn.collect()
        self.assertGreaterEqual(len(idp_items), 4)
        user_item = idp_items[0]
        self.assertIn("mfa_enabled", user_item)
        self.assertNotIn("password", user_item)  # Rule: never reads passwords

        # Verify devices
        dev_conn = DeviceAgentConnector(self.tenant, self.integration_dev.credential_ref)
        dev_items = dev_conn.collect()
        self.assertGreaterEqual(len(dev_items), 3)
        self.assertIn("disk_encrypted", dev_items[0])
        self.assertIn("screen_lock", dev_items[0])

    def test_layer2_normalizer_and_canonical_mapping(self):
        """Verifies Normalizer produces canonical Resource records and syncs specialized domain tables."""
        cloud_conn = CloudProviderConnector(self.tenant, self.integration_aws.credential_ref)
        raw_cloud = cloud_conn.collect()

        resources, count, snapshots = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, raw_cloud
        )
        self.assertEqual(count, len(raw_cloud))
        self.assertEqual(snapshots, len(raw_cloud))

        # Check that canonical Resource exists in database
        db_resource = Resource.objects.for_tenant(self.tenant).filter(type="database").first()
        self.assertIsNotNone(db_resource)
        self.assertIn("storage_encrypted", db_resource.state_json)

        # Check DataStore domain table was automatically synchronized
        ds = DataStore.objects.for_tenant(self.tenant).filter(resource=db_resource).first()
        self.assertIsNotNone(ds)
        self.assertTrue(ds.in_pakistan or ds.region == "us-east-1")

    def test_layer3_resource_store_diff_based_snapshots(self):
        """Verifies snapshots are created ONLY when state changes (diff-based storage)."""
        cloud_conn = CloudProviderConnector(self.tenant, self.integration_aws.credential_ref)
        raw_cloud = cloud_conn.collect()

        # Run 1: First sync creates initial snapshots
        _, _, snaps_1 = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, raw_cloud
        )
        self.assertGreater(snaps_1, 0)
        initial_snap_count = ResourceSnapshot.objects.filter(resource__tenant=self.tenant).count()

        # Run 2: Exact same data -> NO new snapshots should be written!
        _, _, snaps_2 = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, raw_cloud
        )
        self.assertEqual(snaps_2, 0)
        self.assertEqual(
            ResourceSnapshot.objects.filter(resource__tenant=self.tenant).count(),
            initial_snap_count
        )

        # Run 3: Modify one asset configuration -> exactly 1 new snapshot should be written
        modified_cloud = list(raw_cloud)
        modified_cloud[0] = dict(modified_cloud[0])
        modified_cloud[0]["encrypted"] = not modified_cloud[0].get("encrypted", False)

        _, _, snaps_3 = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, modified_cloud
        )
        self.assertEqual(snaps_3, 1)
        self.assertEqual(
            ResourceSnapshot.objects.filter(resource__tenant=self.tenant).count(),
            initial_snap_count + 1
        )

    def test_layer4_test_engine_s9_and_s31_checks(self):
        """
        Verifies test engine execution:
        - Detects encrypted vs unencrypted storage (s.9(2)(a))
        - Detects non-MFA accounts (s.9(2)(c))
        - Detects unencrypted devices (s.9(2)(b))
        - Detects critical data hosted outside Pakistan (s.31(2))
        - Verifies automatic remediation Task generation for failures
        - Verifies automatic Evidence generation for passing checks
        """
        # Ingest all 3 connectors into canonical store
        cloud_items = CloudProviderConnector(self.tenant, self.integration_aws.credential_ref).collect()
        idp_items = IdentityProviderConnector(self.tenant, self.integration_idp.credential_ref).collect()
        dev_items = DeviceAgentConnector(self.tenant, self.integration_dev.credential_ref).collect()

        CanonicalNormalizer.ingest_and_store(self.tenant, self.integration_aws, cloud_items)
        CanonicalNormalizer.ingest_and_store(self.tenant, self.integration_idp, idp_items)
        CanonicalNormalizer.ingest_and_store(self.tenant, self.integration_dev, dev_items)

        # Run test engine
        summary = TestEngine.run_all_checks(self.tenant)

        self.assertGreater(summary["evaluated"], 0)
        self.assertGreater(summary["pass"], 0)
        self.assertGreater(summary["fail"], 0)
        self.assertGreater(summary["tasks_created"], 0)

        # 1. Assert specific test failure: S3 public bucket
        fail_storage = TestResult.objects.for_tenant(self.tenant).filter(
            test__code="T-SEC-STORAGE-ENCRYPT",
            status="fail"
        )
        self.assertTrue(fail_storage.exists())

        # 2. Assert specific test failure: Non-MFA user account
        fail_mfa = TestResult.objects.for_tenant(self.tenant).filter(
            test__code="T-ID-MFA-ENFORCED",
            status="fail"
        )
        self.assertTrue(fail_mfa.exists())

        # 3. Assert specific test failure: Device disk encryption OFF
        fail_dev = TestResult.objects.for_tenant(self.tenant).filter(
            test__code="T-DEV-DISK-ENCRYPT",
            status="fail"
        )
        self.assertTrue(fail_dev.exists())

        # 4. Assert critical data residency failure: us-east-1 database holds critical data
        fail_residency = TestResult.objects.for_tenant(self.tenant).filter(
            test__code="T-XB-01",
            status="fail"
        )
        self.assertTrue(fail_residency.exists())

        # 5. Assert automatic Task creation on test failure
        tasks = Task.objects.for_tenant(self.tenant).filter(source_type="test_result")
        self.assertGreaterEqual(tasks.count(), 4)

        # 6. Assert automatic Evidence creation on passing checks
        evidences = Evidence.objects.for_tenant(self.tenant).filter(source="auto")
        self.assertGreater(evidences.count(), 0)
        for ev in evidences:
            self.assertEqual(len(ev.hash), 64)  # SHA-256 fingerprint verified

    def test_management_command_run_checks(self):
        """Verifies CLI execution of full pipeline."""
        call_command("run_checks", tenant=self.tenant.name)
        # Verify resources exist after CLI command
        self.assertGreater(Resource.objects.for_tenant(self.tenant).count(), 0)
        self.assertGreater(TestResult.objects.for_tenant(self.tenant).count(), 0)


class SecretsConfigurationTests(TestCase):
    """AGENTS.md rule 2: SECRET_KEY must come from the environment, not source."""

    def test_secret_key_loaded_from_environment(self):
        import os
        from django.conf import settings
        self.assertTrue(settings.SECRET_KEY)
        self.assertEqual(settings.SECRET_KEY, os.environ.get('DJANGO_SECRET_KEY'))
        self.assertFalse(settings.SECRET_KEY.startswith('django-insecure-'))

    def test_settings_source_contains_no_hardcoded_secret_key(self):
        from pathlib import Path
        from django.conf import settings
        source = (Path(settings.BASE_DIR) / 'pakcomply_project' / 'settings.py').read_text(encoding='utf-8')
        self.assertNotIn('django-insecure-', source)
        self.assertNotRegex(source, r"SECRET_KEY\s*=\s*['\"]")
