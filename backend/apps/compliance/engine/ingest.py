"""
Pipeline steps 3-8 (BUILD_SPEC 4.2) for one resource that the agent or the
website scanner has just observed: store it, run its tests, then recompute the
findings and mismatches of the tenant's current assessment.
"""
from __future__ import annotations

import logging

from django.utils import timezone

from apps.compliance.models import TestDefinition, TestResult
from apps.inventory.models import Resource

from .registry import CHECK_REGISTRY, TestEngine, seed_test_definitions

logger = logging.getLogger(__name__)


def _tests(prefix: str | None, codes: list[str] | tuple[str, ...] | None):
    qs = TestDefinition.objects.filter(active=True, code__in=list(CHECK_REGISTRY))
    if prefix:
        qs = qs.filter(code__startswith=prefix)
    if codes is not None:
        qs = qs.filter(code__in=list(codes))
    return qs.order_by('code')


def store(tenant, *, type_: str, external_id: str, name: str, state: dict, **fields) -> Resource:
    """Upsert the Resource and write a snapshot if its state changed. ``fields``: integration, region, ..."""
    resource, _ = Resource.objects.update_or_create(
        tenant=tenant, type=type_, external_id=external_id,
        defaults={'name': name[:255], 'state_json': state, 'last_seen': timezone.now(), **fields},
    )
    resource.record_snapshot(state)
    return resource


def evaluate(tenant, resource: Resource, *, prefix: str | None = None, codes=None) -> list[TestResult]:
    """Run every registered test matching ``prefix`` and/or ``codes`` against one resource."""
    seed_test_definitions()
    return [TestEngine.evaluate_resource(tenant, resource, t)[0] for t in _tests(prefix, codes)]


def observe(tenant, *, type_: str, external_id: str, name: str, state: dict, prefix: str) -> list[TestResult]:
    """Upsert the Resource, snapshot it, and run every registered test whose code starts with ``prefix``."""
    seed_test_definitions()
    resource = store(tenant, type_=type_, external_id=external_id, name=name, state=state)
    return evaluate(tenant, resource, prefix=prefix)


def withdraw(tenant, *, external_id: str, prefix: str | None = None, codes=None, reason: str) -> None:
    """Stop a resource counting: newest result per test becomes not_applicable; the Resource is removed."""
    tests = TestDefinition.objects.all()
    if prefix:
        tests = tests.filter(code__startswith=prefix)
    if codes is not None:
        tests = tests.filter(code__in=list(codes))
    for test in tests:
        TestResult.objects.create(tenant=tenant, test=test, resource_id=external_id, status='not_applicable',
                                  evaluated_at=timezone.now(), detail_json={'reason': reason})
    Resource.objects.for_tenant(tenant).filter(external_id=external_id).delete()


def reevaluate_current(tenant) -> None:
    """Recompute findings, risk and mismatches for the tenant's newest assessment, if there is one."""
    from apps.compliance import rule_engine
    from apps.compliance.models import Assessment

    assessment = Assessment.objects.for_tenant(tenant).order_by('-started_at').first()
    if assessment is None:
        return
    try:
        rule_engine.evaluate(assessment)
    except Exception:  # a report must still be stored when re-evaluation fails
        logger.exception('Re-evaluation after a new observation failed')
