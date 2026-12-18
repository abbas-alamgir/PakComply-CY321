import logging
from typing import Any

from django.utils import timezone

from apps.integrations.models import Integration
from apps.tenancy.models import Tenant

from .models import DataStore, Device, Resource

logger = logging.getLogger(__name__)


def _extra(raw_item: dict[str, Any], *keys: str) -> dict[str, Any]:
    """Optional fields the live connectors (Phase 7) add; absent from sample data."""
    return {k: raw_item[k] for k in keys if k in raw_item}


class CanonicalNormalizer:
    """
    Layer 2: Normalizer.
    Converts provider-specific metadata schemas into standard canonical Resource formats.
    Tests are written once against canonical schemas, regardless of provider (AWS/GCP/Azure/Okta).
    """

    @staticmethod
    def normalize(raw_item: dict[str, Any]) -> dict[str, Any]:
        raw_type = raw_item.get("raw_type")

        if raw_type == "storage_bucket":
            return {
                "type": "storage",
                "external_id": raw_item["id"],
                "name": raw_item["name"],
                "owner_user_id": "",
                "region": raw_item.get("region", "pk"),
                "tags": raw_item.get("tags", {}),
                "state_json": {
                    "encrypted": raw_item.get("encrypted", False),
                    "encryption_type": raw_item.get("encryption_type", "None"),
                    "public_access_blocked": raw_item.get("public_access_blocked", False),
                    "versioning_enabled": raw_item.get("versioning_enabled", False),
                    "logging_enabled": raw_item.get("logging_enabled", False),
                    **_extra(raw_item, "provider", "policy_public"),
                },
            }

        elif raw_type == "relational_database":
            return {
                "type": "database",
                "external_id": raw_item["id"],
                "name": raw_item["name"],
                "owner_user_id": "",
                "region": raw_item.get("region", "pk"),
                "tags": raw_item.get("tags", {}),
                "state_json": {
                    "engine": raw_item.get("engine", "postgres"),
                    "storage_encrypted": raw_item.get("storage_encrypted", False),
                    "multi_az": raw_item.get("multi_az", False),
                    "backup_retention_days": raw_item.get("backup_retention_days", 0),
                    "publicly_accessible": raw_item.get("publicly_accessible", False),
                    "holds_critical": raw_item.get("tags", {}).get("HoldsCritical") == "true",
                    **_extra(raw_item, "provider"),
                },
            }

        elif raw_type == "directory_user":
            return {
                "type": "user_account",
                "external_id": raw_item["id"],
                "name": raw_item["name"],
                "owner_user_id": raw_item.get("email", ""),
                "region": "",
                "tags": {"groups": raw_item.get("groups", [])},
                "state_json": {
                    "email": raw_item["email"],
                    "mfa_enabled": raw_item.get("mfa_enabled", False),
                    "is_admin": raw_item.get("is_admin", False),
                    "status": raw_item.get("status", "active"),
                    "days_since_last_login": raw_item.get("days_since_last_login", 0),
                    **_extra(raw_item, "provider", "mfa_enforced", "created_days_ago"),
                },
            }

        elif raw_type == "workstation_device":
            return {
                "type": "device",
                "external_id": raw_item.get("serial_number") or raw_item["id"],
                "name": raw_item["hostname"],
                "owner_user_id": raw_item.get("owner_email", ""),
                "region": "",
                "tags": {"os": raw_item.get("os"), "os_version": raw_item.get("os_version")},
                "state_json": {
                    "hostname": raw_item["hostname"],
                    "serial_number": raw_item.get("serial_number", ""),
                    "os": raw_item.get("os", "Unknown"),
                    "os_version": raw_item.get("os_version", "1.0"),
                    "disk_encrypted": raw_item.get("disk_encrypted", False),
                    "screen_lock": raw_item.get("screen_lock", False),
                    "firewall_enabled": raw_item.get("firewall_enabled", False),
                },
            }

        raise ValueError(f"Unknown raw asset type: {raw_type}")

    @classmethod
    def ingest_and_store(
        cls,
        tenant: Tenant,
        integration: Integration,
        raw_items: list[dict[str, Any]]
    ) -> tuple[list[Resource], int, int]:
        """
        Normalizes raw connector payloads, updates or creates canonical Resources,
        and saves diff-based snapshots only when configuration state has changed.
        Returns: (resources_list, created_count, snapshots_count)
        """
        resources = []
        snapshots_created = 0

        for raw in raw_items:
            norm = cls.normalize(raw)
            resource, created = Resource.objects.update_or_create(
                tenant=tenant,
                type=norm["type"],
                external_id=norm["external_id"],
                defaults={
                    "integration": integration,
                    "name": norm["name"],
                    "owner_user_id": norm["owner_user_id"],
                    "region": norm["region"],
                    "tags": norm["tags"],
                },
            )

            # Record diff-based snapshot
            snapshot, snap_created = resource.record_snapshot(norm["state_json"])
            if snap_created:
                snapshots_created += 1

            # Sync specialized domain models:
            # 1. Device model synchronization
            if norm["type"] == "device":
                Device.objects.update_or_create(
                    tenant=tenant,
                    serial_number=norm["external_id"],
                    defaults={
                        "hostname": norm["name"],
                        "os": norm["state_json"].get("os", "Unknown"),
                        "os_version": norm["state_json"].get("os_version", "1.0"),
                        "disk_encrypted": norm["state_json"].get("disk_encrypted", False),
                        "screen_lock": norm["state_json"].get("screen_lock", False),
                        "agent_last_check": timezone.now(),
                    },
                )

            # 2. DataStore model synchronization (for databases and storage)
            if norm["type"] in ("database", "storage"):
                is_in_pk = norm["region"].lower() in ("pk", "pakistan", "ap-south-pk")
                state = norm["state_json"]
                is_enc = state.get("encrypted", False) or state.get("storage_encrypted", False)
                holds_crit = norm["state_json"].get("holds_critical", False)

                DataStore.objects.update_or_create(
                    tenant=tenant,
                    resource=resource,
                    defaults={
                        "name": norm["name"],
                        "region": norm["region"],
                        "in_pakistan": is_in_pk,
                        "encrypted_at_rest": is_enc,
                        "classification_status": "critical" if holds_crit else "ordinary",
                    },
                )

            resources.append(resource)

        integration.last_sync_at = timezone.now()
        integration.status = "active"
        integration.save(update_fields=["last_sync_at", "status"])

        return resources, len(resources), snapshots_created
