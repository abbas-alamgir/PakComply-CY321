from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.compliance.engine import TestEngine
from apps.compliance.models import Task, TestResult
from apps.core.testing import make_default_integrations, make_full_scope_tenant
from apps.evidence.models import Evidence
from apps.integrations.connectors import (
    CloudProviderConnector,
    DeviceAgentConnector,
    IdentityProviderConnector,
)
from apps.inventory.models import Resource
from apps.inventory.normalizer import CanonicalNormalizer


class TestEnginePipelineTests(TestCase):
    """
    Layer 4: end-to-end pipeline from connectors through the test engine.
    Covers PDPB s.9 security checks and the s.31 residency check.
    """

    def setUp(self):
        self.tenant = make_full_scope_tenant(
            sends_data_abroad=False,
            uses_automated_decisions=False,
            processes_biometric_data=False,
        )
        self.integration_aws, self.integration_idp, self.integration_dev = (
            make_default_integrations(self.tenant)
        )

    def _ingest_all(self):
        for integration, connector_cls in (
            (self.integration_aws, CloudProviderConnector),
            (self.integration_idp, IdentityProviderConnector),
            (self.integration_dev, DeviceAgentConnector),
        ):
            items = connector_cls(self.tenant, integration.credential_ref).collect()
            CanonicalNormalizer.ingest_and_store(self.tenant, integration, items)

    def _failed(self, test_code):
        return TestResult.objects.for_tenant(self.tenant).filter(
            test__code=test_code, status="fail"
        ).exists()

    def test_engine_detects_s9_and_s31_failures(self):
        """
        - Unencrypted storage (s.9(2)(a))
        - Non-MFA accounts (s.9(2)(c))
        - Unencrypted devices (s.9(2)(b))
        - Critical data hosted outside Pakistan (s.31(2))
        - Remediation Tasks for failures, Evidence for passes
        """
        self._ingest_all()
        summary = TestEngine.run_all_checks(self.tenant)

        self.assertGreater(summary["evaluated"], 0)
        self.assertGreater(summary["pass"], 0)
        self.assertGreater(summary["fail"], 0)
        self.assertGreater(summary["tasks_created"], 0)

        self.assertTrue(self._failed("T-SEC-STORAGE-ENCRYPT"))
        self.assertTrue(self._failed("T-ID-MFA-ENFORCED"))
        self.assertTrue(self._failed("T-DEV-DISK-ENCRYPT"))
        self.assertTrue(self._failed("T-XB-01"))

        # Automatic Task creation on test failure
        tasks = Task.objects.for_tenant(self.tenant).filter(source_type="test_result")
        self.assertGreaterEqual(tasks.count(), 4)

        # Automatic Evidence creation on passing checks
        evidences = Evidence.objects.for_tenant(self.tenant).filter(source="auto")
        self.assertGreater(evidences.count(), 0)
        for ev in evidences:
            self.assertEqual(len(ev.hash), 64)  # SHA-256 fingerprint

    def test_management_command_run_checks(self):
        """CLI runs the full pipeline."""
        out = StringIO()
        call_command("run_checks", tenant=self.tenant.name, stdout=out)
        self.assertIn("Pipeline execution completed successfully", out.getvalue())
        self.assertGreater(Resource.objects.for_tenant(self.tenant).count(), 0)
        self.assertGreater(TestResult.objects.for_tenant(self.tenant).count(), 0)
