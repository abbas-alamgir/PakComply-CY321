from django.core.management.base import BaseCommand
from apps.compliance.engine import TestEngine, seed_test_definitions
from apps.integrations.connectors import (
    CloudProviderConnector,
    DeviceAgentConnector,
    IdentityProviderConnector,
)
from apps.integrations.models import Integration
from apps.inventory.normalizer import CanonicalNormalizer
from apps.tenancy.models import Tenant


class Command(BaseCommand):
    help = "Executes compliance assessment pipeline (Layers 1 to 4): Connectors -> Normalizer -> Resource Store -> Test Engine"

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            help='Tenant name or ID to scan. Defaults to all tenants.',
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Starting PakComply Automated Scan Pipeline (Layers 1-4)..."))
        seed_test_definitions()

        tenant_query = options.get('tenant')
        if tenant_query:
            tenants = Tenant.objects.filter(name__icontains=tenant_query)
        else:
            tenants = Tenant.objects.all()

        if not tenants.exists():
            self.stdout.write(self.style.WARNING("No matching tenants found."))
            return

        for tenant in tenants:
            self.stdout.write(self.style.MIGRATE_HEADING(f"\nScanning Tenant: {tenant.name} ({tenant.role})"))

            # Ensure default connectors exist
            int_cloud, _ = Integration.objects.get_or_create(
                tenant=tenant,
                type="aws",
                defaults={"credential_ref": "AWS_RO_CREDENTIAL", "status": "active"},
            )
            int_idp, _ = Integration.objects.get_or_create(
                tenant=tenant,
                type="google_workspace",
                defaults={"credential_ref": "GOOGLE_ADMIN_CREDENTIAL", "status": "active"},
            )
            int_dev, _ = Integration.objects.get_or_create(
                tenant=tenant,
                type="device_agent",
                defaults={"credential_ref": "OSQUERY_FLEET_CREDENTIAL", "status": "active"},
            )

            # Layer 1: Ingestion from Connectors
            cloud_connector = CloudProviderConnector(tenant, int_cloud.credential_ref)
            idp_connector = IdentityProviderConnector(tenant, int_idp.credential_ref)
            dev_connector = DeviceAgentConnector(tenant, int_dev.credential_ref)

            raw_cloud = cloud_connector.collect()
            raw_idp = idp_connector.collect()
            raw_dev = dev_connector.collect()

            self.stdout.write(f"  [Layer 1 Connectors] Collected {len(raw_cloud)} cloud items, {len(raw_idp)} identity accounts, {len(raw_dev)} devices.")

            # Layer 2 & 3: Normalizer & Resource Store
            r_cloud, n_cloud, s_cloud = CanonicalNormalizer.ingest_and_store(tenant, int_cloud, raw_cloud)
            r_idp, n_idp, s_idp = CanonicalNormalizer.ingest_and_store(tenant, int_idp, raw_idp)
            r_dev, n_dev, s_dev = CanonicalNormalizer.ingest_and_store(tenant, int_dev, raw_dev)

            total_resources = n_cloud + n_idp + n_dev
            total_snapshots = s_cloud + s_idp + s_dev

            self.stdout.write(f"  [Layer 2 & 3 Resource Store] Synced {total_resources} canonical resources ({total_snapshots} new diff snapshots).")

            # Layer 4: Test Engine
            summary = TestEngine.run_all_checks(tenant)

            self.stdout.write(self.style.SUCCESS(
                f"  [Layer 4 Test Engine] Evaluated: {summary['evaluated']} | "
                f"Pass: {summary['pass']} | Fail: {summary['fail']} | "
                f"Needs Data: {summary['needs_data']} | Tasks Created: {summary['tasks_created']}"
            ))

        self.stdout.write(self.style.SUCCESS("\nPipeline execution completed successfully."))
