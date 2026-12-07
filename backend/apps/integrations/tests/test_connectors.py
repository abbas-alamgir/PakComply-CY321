from django.test import TestCase

from apps.core.testing import make_default_integrations, make_full_scope_tenant
from apps.integrations.connectors import (
    CloudProviderConnector,
    DeviceAgentConnector,
    IdentityProviderConnector,
)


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
        cloud_conn = CloudProviderConnector(self.tenant, self.integration_aws.credential_ref)
        cloud_items = cloud_conn.collect()
        self.assertGreaterEqual(len(cloud_items), 4)

        # Credential resolved without storing secrets in DB
        self.assertTrue(cloud_conn.get_credential().startswith("vault_resolved_token"))

        bucket = next(item for item in cloud_items if item["raw_type"] == "storage_bucket")
        self.assertIn("encrypted", bucket)
        self.assertIn("public_access_blocked", bucket)
        self.assertNotIn("file_contents", bucket)  # Rule: never reads content

    def test_identity_connector_never_reads_passwords(self):
        idp_conn = IdentityProviderConnector(self.tenant, self.integration_idp.credential_ref)
        idp_items = idp_conn.collect()
        self.assertGreaterEqual(len(idp_items), 4)
        user_item = idp_items[0]
        self.assertIn("mfa_enabled", user_item)
        self.assertNotIn("password", user_item)  # Rule: never reads passwords

    def test_device_connector_reports_security_posture(self):
        dev_conn = DeviceAgentConnector(self.tenant, self.integration_dev.credential_ref)
        dev_items = dev_conn.collect()
        self.assertGreaterEqual(len(dev_items), 3)
        self.assertIn("disk_encrypted", dev_items[0])
        self.assertIn("screen_lock", dev_items[0])
