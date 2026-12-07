from django.test import TestCase

from apps.core.testing import make_default_integrations, make_full_scope_tenant
from apps.integrations.connectors import CloudProviderConnector
from apps.inventory.models import DataStore, Resource, ResourceSnapshot
from apps.inventory.normalizer import CanonicalNormalizer


class NormalizerTests(TestCase):
    """Layers 2-3: canonical mapping and diff-based snapshot storage."""

    def setUp(self):
        self.tenant = make_full_scope_tenant(
            sends_data_abroad=False,
            uses_automated_decisions=False,
            processes_biometric_data=False,
        )
        self.integration_aws, _, _ = make_default_integrations(self.tenant)
        self.raw_cloud = CloudProviderConnector(
            self.tenant, self.integration_aws.credential_ref
        ).collect()

    def test_normalizer_and_canonical_mapping(self):
        """Normalizer produces canonical Resource records and syncs domain tables."""
        resources, count, snapshots = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, self.raw_cloud
        )
        self.assertEqual(count, len(self.raw_cloud))
        self.assertEqual(snapshots, len(self.raw_cloud))

        db_resource = Resource.objects.for_tenant(self.tenant).filter(type="database").first()
        self.assertIsNotNone(db_resource)
        self.assertIn("storage_encrypted", db_resource.state_json)

        # DataStore domain table was automatically synchronised
        ds = DataStore.objects.for_tenant(self.tenant).filter(resource=db_resource).first()
        self.assertIsNotNone(ds)
        self.assertTrue(ds.in_pakistan or ds.region == "us-east-1")

    def test_resource_store_diff_based_snapshots(self):
        """Snapshots are created ONLY when state changes."""
        def snapshot_count():
            return ResourceSnapshot.objects.filter(resource__tenant=self.tenant).count()

        # Run 1: first sync creates initial snapshots
        _, _, snaps_1 = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, self.raw_cloud
        )
        self.assertGreater(snaps_1, 0)
        initial_snap_count = snapshot_count()

        # Run 2: identical data -> no new snapshots
        _, _, snaps_2 = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, self.raw_cloud
        )
        self.assertEqual(snaps_2, 0)
        self.assertEqual(snapshot_count(), initial_snap_count)

        # Run 3: one asset changed -> exactly one new snapshot
        modified_cloud = list(self.raw_cloud)
        modified_cloud[0] = dict(modified_cloud[0])
        modified_cloud[0]["encrypted"] = not modified_cloud[0].get("encrypted", False)

        _, _, snaps_3 = CanonicalNormalizer.ingest_and_store(
            self.tenant, self.integration_aws, modified_cloud
        )
        self.assertEqual(snaps_3, 1)
        self.assertEqual(snapshot_count(), initial_snap_count + 1)
