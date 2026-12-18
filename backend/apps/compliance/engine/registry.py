import hashlib
import json
import logging
from collections.abc import Callable
from typing import Any

from django.utils import timezone

from apps.compliance.models import Framework, Task, TestDefinition, TestResult
from apps.evidence.models import Evidence
from apps.inventory.models import Resource
from apps.tenancy.models import Tenant

from .checks import devices, website
from .checks.s9_security import (
    check_admin_count,
    check_admin_mfa,
    check_critical_data_residency,
    check_database_encryption,
    check_database_public,
    check_mfa_enforcement,
    check_offboarding,
    check_storage_encryption,
    check_storage_no_public,
)

logger = logging.getLogger(__name__)

# Registry of built-in automated check evaluators
CHECK_REGISTRY: dict[str, Callable[[Tenant, Resource], tuple[str, dict[str, Any]]]] = {
    "T-CLD-S3-ENC": check_storage_encryption,
    "T-CLD-S3-PUBLIC": check_storage_no_public,
    "T-CLD-RDS-ENC": check_database_encryption,
    "T-CLD-RDS-PUBLIC": check_database_public,
    "T-IDP-MFA-ALL": check_mfa_enforcement,
    "T-IDP-ADMIN-MFA": check_admin_mfa,
    "T-IDP-ADMIN-COUNT": check_admin_count,
    "T-IDP-INACTIVE-90": check_offboarding,
    "T-DEV-DISK-ENC": devices.check_disk_encryption,
    "T-DEV-SCREENLOCK": devices.check_screen_lock,
    "T-DEV-FIREWALL": devices.check_firewall,
    "T-DEV-AV": devices.check_antivirus,
    "T-DEV-PATCH-30": devices.check_patch_age,
    "T-DEV-STALE": devices.check_stale,
    "T-WEB-HTTPS": website.check_web_https,
    "T-WEB-POLICY-LINK": website.check_web_policy_link,
    "T-WEB-CONSENT-BANNER": website.check_web_consent_banner,
    "T-WEB-TRACKERS-PRECONSENT": website.check_web_trackers_preconsent,
    "T-WEB-PRETICKED": website.check_web_preticked,
    "T-WEB-CONTACT": website.check_web_contact,
    "T-XB-01": check_critical_data_residency,
}

def seed_test_definitions() -> None:
    """Load the test catalogue (seed/tests.yaml, via the rulebook loader) if it is missing."""
    from apps.compliance.rulebook import ensure_loaded

    ensure_loaded()


def current_framework_version() -> str:
    return Framework.objects.filter(code="PDPB-2023").values_list("version", flat=True).first() or ""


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
    ) -> tuple[TestResult, bool]:
        """
        Runs one test against one resource.
        Returns (test_result, task_created_bool).
        """
        checker_fn = CHECK_REGISTRY.get(test_def.code)
        if not checker_fn:
            logger.warning(f"No evaluator registered for test code: {test_def.code}")
            status, detail = "needs_evidence", {"reason": f"No check implementation for {test_def.code}"}
        else:
            status, detail = checker_fn(tenant, resource)

        # Write or update TestResult
        test_result = TestResult.objects.create(
            tenant=tenant,
            test=test_def,
            resource_id=resource.external_id,
            status=status,
            evaluated_at=timezone.now(),
            detail_json=detail,
            framework_version=current_framework_version(),
        )

        task_created = False

        # If result failed (or changed from pass to fail), automatically create a remediation Task
        if status == "fail":
            existing_task = Task.objects.for_tenant(tenant).filter(
                source_type="test_result",
                source_id=f"{test_def.code}:{resource.external_id}",
                status__in=["open", "in_progress"],
            ).first()

            if not existing_task:
                Task.objects.create(
                    tenant=tenant,
                    source_type="test_result",
                    source_id=f"{test_def.code}:{resource.external_id}",
                    title=f"Fix {test_def.name} on {resource.name or resource.external_id}",
                    description=detail.get("remediation", test_def.remediation_text),
                    status="open",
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
    def run_all_checks(cls, tenant: Tenant) -> dict[str, Any]:
        """
        Executes all applicable test definitions across all tenant canonical resources.
        """
        seed_test_definitions()
        # Only tests the engine implements; the catalogue also lists later-phase tests.
        test_defs = TestDefinition.objects.filter(active=True, code__in=list(CHECK_REGISTRY))
        resources = Resource.objects.for_tenant(tenant)

        summary = {
            "evaluated": 0,
            "pass": 0,  # nosec B105 - a test-result count, not a password
            "fail": 0,
            "needs_evidence": 0,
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
