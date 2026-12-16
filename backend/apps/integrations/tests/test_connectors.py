from django.test import TestCase

from apps.core.testing import make_default_integrations, make_full_scope_tenant
from apps.integrations.connectors import (
    CloudProviderConnector,
    DeviceAgentConnector,
    IdentityProviderConnector,
)
from apps.integrations.connectors.base import CredentialMissing


class ConnectorTests(TestCase):
    """Layer 1: connectors pull configuration metadata only, never raw payload contents."""

    def setUp(self):
        self.tenant = make_full_scope_tenant(
            sends_data_abroad=False,
            uses_automated_decisions=False,
            processes_biometric_data=False,
        )
        self.integration_aws, self.integration_idp, self.integration_dev = (
            make_default_integrations(self.tenant)
        )

    def test_cloud_connector_returns_metadata_only(self):
        cloud_conn = CloudProviderConnector(self.integration_aws)
        cloud_items = cloud_conn.collect()
        self.assertGreaterEqual(len(cloud_items), 4)

        bucket = next(item for item in cloud_items if item["raw_type"] == "storage_bucket")
        self.assertIn("encrypted", bucket)
        self.assertIn("public_access_blocked", bucket)
        self.assertNotIn("file_contents", bucket)  # Rule: never reads content

    def test_identity_connector_never_reads_passwords(self):
        idp_conn = IdentityProviderConnector(self.integration_idp)
        idp_items = idp_conn.collect()
        self.assertGreaterEqual(len(idp_items), 4)
        user_item = idp_items[0]
        self.assertIn("mfa_enabled", user_item)
        self.assertNotIn("password", user_item)  # Rule: never reads passwords

    def test_device_connector_reports_security_posture(self):
        dev_conn = DeviceAgentConnector(self.integration_dev)
        dev_items = dev_conn.collect()
        self.assertGreaterEqual(len(dev_items), 3)
        self.assertIn("disk_encrypted", dev_items[0])
        self.assertIn("screen_lock", dev_items[0])


class CredentialStorageTests(TestCase):
    """Connector credentials are stored only encrypted and never exposed (BUILD_SPEC 13.3)."""

    def setUp(self):
        self.tenant = make_full_scope_tenant()
        self.integration, _, _ = make_default_integrations(self.tenant)

    def test_credential_is_encrypted_at_rest_and_decrypts_for_the_connector(self):
        self.integration.set_credential("AKIA-example-read-only-secret")
        self.integration.save()
        self.integration.refresh_from_db()

        self.assertNotIn("AKIA-example-read-only-secret", self.integration.credential_enc)
        self.assertTrue(self.integration.has_credential)
        connector = CloudProviderConnector(self.integration)
        self.assertEqual(connector.get_credential(), "AKIA-example-read-only-secret")

    def test_missing_credential_raises_instead_of_returning_a_placeholder(self):
        connector = CloudProviderConnector(self.integration)
        with self.assertRaises(CredentialMissing):
            connector.get_credential()

    def test_serializer_never_returns_the_credential(self):
        from apps.integrations.serializers import IntegrationSerializer

        self.integration.set_credential("super-secret-value")
        self.integration.save()
        data = IntegrationSerializer(self.integration).data
        self.assertNotIn("credential_enc", data)
        self.assertNotIn("super-secret-value", str(data))
        self.assertTrue(data["has_credential"])
