import hashlib
import json
import logging
from typing import Callable, Dict, List, Tuple, Any
from django.utils import timezone
from apps.compliance.models import Task, TestDefinition, TestResult
from apps.evidence.models import Evidence
from apps.inventory.models import Resource
from apps.tenancy.models import Tenant

from .checks.s9_security import (
    check_storage_encryption,
    check_storage_no_public,
    check_database_encryption,
    check_mfa_enforcement,
    check_offboarding,
    check_laptop_disk_encryption,
    check_laptop_screen_lock,
    check_critical_data_residency,
)

logger = logging.getLogger(__name__)

# Registry of built-in automated check evaluators
CHECK_REGISTRY: Dict[str, Callable[[Tenant, Resource], Tuple[str, Dict[str, Any]]]] = {
    "T-SEC-STORAGE-ENCRYPT": check_storage_encryption,
    "T-SEC-STORAGE-NO-PUBLIC": check_storage_no_public,
    "T-SEC-DB-ENCRYPT": check_database_encryption,
    "T-ID-MFA-ENFORCED": check_mfa_enforcement,
    "T-ID-OFFBOARDING": check_offboarding,
    "T-DEV-DISK-ENCRYPT": check_laptop_disk_encryption,
    "T-DEV-SCREEN-LOCK": check_laptop_screen_lock,
    "T-XB-01": check_critical_data_residency,
}

# Default definitions to seed into TestDefinition catalog
TEST_METADATA = [
    {
        "code": "T-SEC-STORAGE-ENCRYPT",
        "name": "Cloud Storage Buckets Encrypted at Rest",
        "kind": "config",
        "target_type": "storage",
        "logic_ref": "apps.compliance.engine.checks.check_storage_encryption",
        "schedule": "hourly",
        "severity": "high",
        "remediation_text": "Enable AES256 or KMS encryption on the storage bucket.",
    },
    {
        "code": "T-SEC-STORAGE-NO-PUBLIC",
        "name": "Cloud Storage Public Access Blocked",
        "kind": "config",
        "target_type": "storage",
        "logic_ref": "apps.compliance.engine.checks.check_storage_no_public",
        "schedule": "hourly",
        "severity": "high",
        "remediation_text": "Enable 'Block Public Access' setting on the bucket.",
    },
    {
        "code": "T-SEC-DB-ENCRYPT",
        "name": "Database Volume Encryption Enabled",
        "kind": "config",
        "target_type": "database",
        "logic_ref": "apps.compliance.engine.checks.check_database_encryption",
        "schedule": "hourly",
        "severity": "high",
        "remediation_text": "Enable KMS storage encryption on the database cluster.",
    },
    {
        "code": "T-ID-MFA-ENFORCED",
        "name": "Multi-Factor Authentication Enforced on Accounts",
        "kind": "data_model",
        "target_type": "user_account",
        "logic_ref": "apps.compliance.engine.checks.check_mfa_enforcement",
        "schedule": "hourly",
        "severity": "high",
        "remediation_text": "Enforce MFA for all user accounts in the identity provider.",
    },
    {
        "code": "T-ID-OFFBOARDING",
        "name": "Inactive Accounts Deprovisioned (> 90 Days)",
        "kind": "clock",
        "target_type": "user_account",
        "logic_ref": "apps.compliance.engine.checks.check_offboarding",
        "schedule": "daily",
        "severity": "medium",
        "remediation_text": "Suspend or remove user accounts inactive for > 90 days.",
    },
    {
        "code": "T-DEV-DISK-ENCRYPT",
        "name": "Endpoint Laptop Disk Encryption Active",
        "kind": "config",
        "target_type": "device",
        "logic_ref": "apps.compliance.engine.checks.check_laptop_disk_encryption",
        "schedule": "hourly",
        "severity": "high",
        "remediation_text": "Enable FileVault (macOS) or BitLocker (Windows) via MDM.",
    },
    {
        "code": "T-DEV-SCREEN-LOCK",
        "name": "Endpoint Screen Lock Password Configured",
        "kind": "config",
        "target_type": "device",
        "logic_ref": "apps.compliance.engine.checks.check_laptop_screen_lock",
        "schedule": "hourly",
        "severity": "medium",
        "remediation_text": "Enforce 5-minute screen lock timeout policy via MDM.",
    },
    {
        "code": "T-XB-01",
        "name": "Critical Personal Data Residency Inside Pakistan",
        "kind": "config",
        "target_type": "database",
        "logic_ref": "apps.compliance.engine.checks.check_critical_data_residency",
        "schedule": "hourly",
        "severity": "high",
        "remediation_text": "Relocate critical personal data stores to Pakistan infrastructure (s.31(2)).",
    },
]


def seed_test_definitions() -> int:
    """Ensures standard PDPB s.9 & s.31 test definitions exist in the database."""
    created_count = 0
    for meta in TEST_METADATA:
        _, created = TestDefinition.objects.update_or_create(
            code=meta["code"],
            defaults=meta,
        )
        if created:
            created_count += 1
    return created_count


class TestEngine:
    """
    Layer 4: Continuous Automated Test Engine.
    Evaluates canonical resources, writes TestResult records,
    creates Tasks on test failures, and auto-captures Evidence on passes.
    """

    @classmethod
    def evaluate_resource(
        cls,
        tenant: Tenant,
        resource: Resource,
        test_def: TestDefinition,
    ) -> Tuple[TestResult, bool]:
        """
        Runs one test against one resource.
        Returns (test_result, task_created_bool).
        """
        checker_fn = CHECK_REGISTRY.get(test_def.code)
        if not checker_fn:
            logger.warning(f"No evaluator registered for test code: {test_def.code}")
            status, detail = "needs_data", {"reason": f"No check implementation for {test_def.code}"}
        else:
            status, detail = checker_fn(tenant, resource)

        # Get the previous result for change detection
        previous_result = (
            TestResult.objects.for_tenant(tenant)
            .filter(test=test_def, resource_id=resource.external_id)
            .first()
        )
        prev_status = previous_result.status if previous_result else None

        # Write or update TestResult
        test_result = TestResult.objects.create(
            tenant=tenant,
            test=test_def,
            resource_id=resource.external_id,
            status=status,
            evaluated_at=timezone.now(),
            detail_json=detail,
            framework_version="2023 Draft",
        )

        task_created = False

        # If result failed (or changed from pass to fail), automatically create a remediation Task
        if status == "fail":
            existing_task = Task.objects.for_tenant(tenant).filter(
                source_type="test_result",
                source_id=f"{test_def.code}:{resource.external_id}",
                status__in=["todo", "in_progress"],
            ).first()

            if not existing_task:
                Task.objects.create(
                    tenant=tenant,
                    source_type="test_result",
                    source_id=f"{test_def.code}:{resource.external_id}",
                    title=f"Fix {test_def.name} on {resource.name or resource.external_id}",
                    description=detail.get("remediation", test_def.remediation_text),
                    status="todo",
                    priority=test_def.severity,
                )
                task_created = True

        # If result passed, auto-capture evidence fingerprint
        elif status == "pass":
            evidence_hash = hashlib.sha256(
                json.dumps(detail, sort_keys=True).encode("utf-8")
            ).hexdigest()

            # Record automated evidence if not already captured
            if not Evidence.objects.for_tenant(tenant).filter(hash=evidence_hash).exists():
                Evidence.objects.create(
                    tenant=tenant,
                    source="auto",
                    test_result=test_result,
                    file_name=f"auto-test-{test_def.code}-{resource.external_id}.json",
                    file_size=len(json.dumps(detail)),
                    mime_type="application/json",
                    hash=evidence_hash,
                )

        return test_result, task_created

    @classmethod
    def run_all_checks(cls, tenant: Tenant) -> Dict[str, Any]:
        """
        Executes all applicable test definitions across all tenant canonical resources.
        """
        seed_test_definitions()
        test_defs = TestDefinition.objects.all()
        resources = Resource.objects.for_tenant(tenant)

        summary = {
            "evaluated": 0,
            "pass": 0,
            "fail": 0,
            "needs_data": 0,
            "not_applicable": 0,
            "tasks_created": 0,
        }

        for test_def in test_defs:
            # Match resources by target_type
            target_resources = resources.filter(type=test_def.target_type)
            if not target_resources.exists() and test_def.target_type in ("database", "storage"):
                # E.g. T-XB-01 checks databases or storage
                target_resources = resources.filter(type__in=["database", "storage"])

            for resource in target_resources:
                res, task_created = cls.evaluate_resource(tenant, resource, test_def)
                summary["evaluated"] += 1
                summary[res.status] = summary.get(res.status, 0) + 1
                if task_created:
                    summary["tasks_created"] += 1

        return summary
