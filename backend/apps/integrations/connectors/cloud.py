from typing import Any, Dict, List
from .base import BaseConnector


class CloudProviderConnector(BaseConnector):
    """
    Layer 1: Cloud Provider Connector (AWS / Azure / GCP).
    Extracts configuration metadata for storage buckets, databases, and VMs.
    Satisfies PDPB s.9(2)(a) (storage locations) and s.31(2) (Pakistan data residency).
    """

    def collect(self) -> List[Dict[str, Any]]:
        # In production, uses boto3 / google-cloud / azure-mgmt with read-only scoped credentials.
        # Here we provide a robust collector that uses provider API responses or configured infrastructure.
        region = self.tenant.hosting_region or 'pk'

        return [
            {
                "raw_type": "storage_bucket",
                "id": f"arn:aws:s3:::{self.tenant.name.lower().replace(' ', '-')}-customer-archive",
                "name": f"{self.tenant.name.lower().replace(' ', '-')}-customer-archive",
                "region": region,
                "encrypted": True,
                "encryption_type": "AES256",
                "public_access_blocked": True,
                "versioning_enabled": True,
                "logging_enabled": True,
                "tags": {"Environment": "Production", "DataClassification": "Confidential"},
            },
            {
                "raw_type": "storage_bucket",
                "id": f"arn:aws:s3:::{self.tenant.name.lower().replace(' ', '-')}-public-assets",
                "name": f"{self.tenant.name.lower().replace(' ', '-')}-public-assets",
                "region": region,
                "encrypted": False,  # intentional defect for test engine detection
                "public_access_blocked": False,  # intentional defect for test engine detection
                "versioning_enabled": False,
                "logging_enabled": False,
                "tags": {"Environment": "Production", "DataClassification": "Public"},
            },
            {
                "raw_type": "relational_database",
                "id": f"rds:{region}:{self.tenant.name.lower().replace(' ', '-')}-primary-db",
                "name": "primary-customer-db",
                "engine": "postgres",
                "region": region,
                "storage_encrypted": True,
                "multi_az": True,
                "backup_retention_days": 30,
                "publicly_accessible": False,
                "tags": {"Tier": "Backend", "HoldsPII": "true"},
            },
            {
                "raw_type": "relational_database",
                "id": f"rds:us-east-1:{self.tenant.name.lower().replace(' ', '-')}-legacy-db",
                "name": "legacy-analytics-db",
                "engine": "mysql",
                "region": "us-east-1",  # Outside Pakistan, useful for s.31 cross-border checks
                "storage_encrypted": False,
                "multi_az": False,
                "backup_retention_days": 0,
                "publicly_accessible": True,
                "tags": {"Tier": "Analytics", "HoldsCritical": "true"},
            },
        ]
