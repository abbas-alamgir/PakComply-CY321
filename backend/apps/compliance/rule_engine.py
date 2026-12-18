"""
Rule engine (BUILD_SPEC 9.2): turns test results and answers into one Finding per
applicable requirement, with risk, a recommendation, mismatches and remediation tasks.

    evaluate(assessment) -> EvaluationSummary

Steps, per applicable requirement:
1. collect the latest automatic result per (test, resource) of every mapped test,
   skipping not_applicable results and anything covered by an active TestException;
2. for a question with an automatic check, a current automatic result (newer than
   the test's freshness_hours) replaces the answer; otherwise the answer is used;
3. status = worst of fail > partial > needs_evidence > pass; no results at all is
   needs_evidence; pending_commission only when every result is pending. A
   Commission-defined requirement never reports fail: it is pending_commission
   until it passes (AGENTS.md rule 5);
4. an answer that claims more than the check observed is a Mismatch; an answer
   that claims less gets a note asking the user to confirm it.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone

from . import rewording, risk
from .models import (
    Answer,
    Assessment,
    Control,
    Finding,
    Mismatch,
    Question,
    Recommendation,
    RecommendationTemplate,
    Requirement,
    Task,
    TestDefinition,
    TestException,
    TestResult,
)

ORDER = ['fail', 'partial', 'needs_evidence', 'pass']  # worst first
CLAIM_RANK = {'pass': 3, 'partial': 2, 'fail': 1}  # nosec B105 - result names, not passwords
ANSWER_CLAIM = {'yes': 'pass', 'partial': 'partial', 'no': 'fail'}
PUBLIC_TEST_KINDS = frozenset({'website'})
PLACEHOLDER = re.compile(r'\{(\w+)\}')
PLACEHOLDER_DEFAULTS = {
    'store_name': 'the affected data stores',
    'activity_name': 'each affected processing activity',
    'vendor_name': 'each vendor that receives personal data',
    'missing_items': 'the items listed in s.7(1)',
    'device_count': 'all',
    'user_count': 'all',
}


def worst(statuses) -> str:
    present = [s for s in statuses if s in ORDER]
    return min(present, key=ORDER.index) if present else 'needs_evidence'


@dataclass
class _Evaluated:
    requirement: Requirement
    status: str
    rationale: list[str] = field(default_factory=list)
    public: bool = False
    mismatches: list[tuple[Question, Answer, list[TestResult]]] = field(default_factory=list)
    failing_resources: list[str] = field(default_factory=list)


@dataclass
class EvaluationSummary:
    findings: int
    failing: int
    mismatches: int
    tasks_created: int
    readiness_pct: object
    weighted_score: object


class _Context:
    """Everything one evaluation reads, loaded once."""

    def __init__(self, assessment: Assessment, now):
        self.assessment = assessment
        self.tenant = assessment.tenant
        self.now = now
        tenant = self.tenant
        self.exceptions = [
            e for e in TestException.objects.for_tenant(tenant).filter(approved_at__isnull=False, expires_at__gt=now)
        ]
        # Latest automatic result per (test, resource).
        self.auto: dict[int, dict[str, TestResult]] = defaultdict(dict)
        for r in (TestResult.objects.for_tenant(tenant).filter(source='automatic')
                  .select_related('test').order_by('-evaluated_at')):
            self.auto[r.test_id].setdefault(r.resource_id or '', r)
        self.answer_results = {
            r.test_id: r for r in TestResult.objects.for_tenant(tenant)
            .filter(assessment=assessment, source='questionnaire')
        }
        self.answers = {
            a.question_id: a for a in Answer.objects.for_tenant(tenant).filter(assessment=assessment)
        }
        self.tests_by_code = {t.code: t for t in TestDefinition.objects.filter(active=True)}

    def snoozed(self, result: TestResult) -> bool:
        return any(
            e.test_id == result.test_id and (not e.resource_id or e.resource_id == (result.resource_id or ''))
            for e in self.exceptions
        )

    def current_auto(self, test: TestDefinition) -> list[TestResult]:
        """Current, non-snoozed, applicable automatic results of one test (one per resource)."""
        cutoff = self.now - timedelta(hours=test.freshness_hours or 24)
        return [
            r for r in self.auto.get(test.pk, {}).values()
            if r.evaluated_at >= cutoff and r.status != 'not_applicable' and not self.snoozed(r)
        ]


def _evaluate_requirement(req: Requirement, ctx: _Context) -> _Evaluated:
    statuses: list[str] = []
    ev = _Evaluated(req, 'needs_evidence')
    used_auto: set[int] = set()

    questions = [q for q in req.questions.all() if q.active and q.is_applicable_to_tenant(ctx.tenant)]
    for q in questions:
        auto_test = ctx.tests_by_code.get(q.auto_check_test_code) if q.auto_check_test_code else None
        auto_results = ctx.current_auto(auto_test) if auto_test else []
        answer = ctx.answers.get(q.code)
        answer_result = ctx.answer_results.get(q.test_id)
        if auto_results:
            used_auto.add(auto_test.pk)
            observed = worst(r.status for r in auto_results)
            statuses.append(observed)
            claimed = ANSWER_CLAIM.get(answer.value) if answer else None
            if claimed and observed in CLAIM_RANK:
                if CLAIM_RANK[claimed] > CLAIM_RANK[observed]:
                    ev.mismatches.append((q, answer, auto_results))
                elif CLAIM_RANK[claimed] < CLAIM_RANK[observed]:
                    ev.rationale.append(
                        f'{q.code}: you answered "{answer.value}", but {auto_test.code} passed. '
                        'Please confirm your answer.'
                    )
        elif answer_result and answer_result.status != 'not_applicable':
            statuses.append(answer_result.status)

    for control in req.controls.all():
        for test in control.tests.all():
            if test.pk in used_auto or not test.active or test.kind == 'questionnaire':
                continue
            used_auto.add(test.pk)
            results = ctx.current_auto(test)
            if not results:
                continue
            statuses.append(worst(r.status for r in results))
            failing = [r for r in results if r.status in ('fail', 'partial')]
            ev.failing_resources += [r.resource_id for r in failing if r.resource_id]
            if failing and (test.kind in PUBLIC_TEST_KINDS or 'PUBLIC' in test.code):
                ev.public = True

    pending = [s for s in statuses if s == 'pending_commission']
    others = [s for s in statuses if s != 'pending_commission']
    if pending and not others:
        ev.status = 'pending_commission'
    else:
        ev.status = worst(others)  # no results at all -> needs_evidence
    if not statuses:
        ev.rationale.append('No answer or current automatic result yet.')
    if req.commission_defined and ev.status != 'pass':
        ev.status = 'pending_commission'
        ev.rationale.append('The Commission has not yet set the standard for this rule.')
    return ev


def _recommendation_text(template: RecommendationTemplate, ev: _Evaluated) -> str:
    values = dict(PLACEHOLDER_DEFAULTS)
    if ev.failing_resources:
        values['store_name'] = ', '.join(sorted(set(ev.failing_resources))[:5])
    return PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template.text_en)


@transaction.atomic
def evaluate(assessment: Assessment, now=None) -> EvaluationSummary:
    now = now or timezone.now()
    tenant = assessment.tenant
    ctx = _Context(assessment, now)

    requirements = (
        Requirement.objects.filter(framework=assessment.framework, active=True)
        .prefetch_related(
            Prefetch('questions', queryset=Question.objects.filter(active=True)),
            Prefetch('controls', queryset=Control.objects.filter(tenant__isnull=True).prefetch_related('tests')),
            Prefetch('recommendation_templates', queryset=RecommendationTemplate.objects.filter(active=True)),
        )
        .order_by('order', 'id')
    )
    applicable = [r for r in requirements if r.is_applicable_to_tenant(tenant)]

    Finding.objects.for_tenant(tenant).filter(assessment=assessment).delete()  # recommendations cascade
    Mismatch.objects.for_tenant(tenant).filter(assessment=assessment, resolved_at__isnull=True).delete()

    scored: list[tuple[str, risk.Risk]] = []
    reword_on, reworded = rewording.enabled(tenant), 0
    failing = tasks_created = mismatch_count = 0
    for req in applicable:
        ev = _evaluate_requirement(req, ctx)
        has_mismatch = bool(ev.mismatches)
        r = risk.score(req, ev.status, tenant, mismatch=has_mismatch, public=ev.public)
        scored.append((ev.status, r))
        finding = Finding.objects.create(
            tenant=tenant, assessment=assessment, requirement=req, status=ev.status,
            impact=r.impact, likelihood=r.likelihood, exposure=r.exposure, risk_score=r.score,
            risk_band=r.band, rationale='\n'.join(ev.rationale), mismatch=has_mismatch, evaluated_at=now,
        )
        for q, answer, results in ev.mismatches:
            m = Mismatch.objects.create(
                tenant=tenant, assessment=assessment, requirement=req, question=q,
                claimed_value=answer.value, observed_status=worst(x.status for x in results),
                observed_summary=', '.join(f'{x.test.code} {x.resource_id or ""}: {x.status}'.replace('  ', ' ')
                                           for x in results)[:1000],
            )
            m.source_test_results.set(results)
            mismatch_count += 1
            from apps.privacy_ops.alerts import raise_alert
            raise_alert(tenant.pk, 'mismatch', f'mismatch:{assessment.pk}:{q.code}',
                        title=f'{q.code}: the answer claims more than {m.observed_summary[:80]} shows',
                        object_type='mismatch', object_id=str(m.pk))

        if ev.status in risk.NOT_PASSING:
            templates = list(req.recommendation_templates.all())
            if templates:
                template = templates[0]
                priority, days = risk.PRIORITY[r.band]
                text = _recommendation_text(template, ev)
                if reword_on and reworded < rewording.MAX_PER_RUN:
                    text, _ = rewording.reword(text, template.bill_reference, tenant)
                    reworded += 1
                Recommendation.objects.create(
                    tenant=tenant, finding=finding, text=text,
                    bill_reference=template.bill_reference, priority=priority, effort=template.effort,
                    suggested_due_days=days,
                )
        if ev.status in ('fail', 'partial'):
            failing += 1
            tasks_created += _ensure_task(finding, now)

    statuses = [s for s, _ in scored]
    assessment.readiness_pct = risk.readiness_pct(statuses)
    assessment.weighted_score = risk.weighted_score(scored)
    assessment.save(update_fields=['readiness_pct', 'weighted_score', 'updated_at'])
    return EvaluationSummary(len(scored), failing, mismatch_count, tasks_created,
                             assessment.readiness_pct, assessment.weighted_score)


def _ensure_task(finding: Finding, now) -> int:
    """One open remediation task per failing requirement; an existing open one is kept."""
    req = finding.requirement
    exists = Task.objects.for_tenant(finding.tenant).filter(
        source_type='finding', source_id=req.id, status__in=['open', 'in_progress'],
    ).exists()
    if exists:
        return 0
    rec = getattr(finding, 'recommendation', None)
    priority = {'critical': 'high', 'high': 'high', 'medium': 'medium', 'low': 'low'}[finding.risk_band]
    days = rec.suggested_due_days if rec else risk.PRIORITY[finding.risk_band][1]
    Task.objects.create(
        tenant=finding.tenant, source_type='finding', source_id=req.id,
        title=f'{req.id}: {req.title}'[:255],
        description=rec.text if rec else req.plain_text,
        due_at=now + timedelta(days=days), priority=priority,
    )
    return 1


def requirement_statuses(assessment: Assessment) -> dict[str, str]:
    return dict(Finding.objects.for_tenant(assessment.tenant).filter(assessment=assessment)
                .values_list('requirement_id', 'status'))


def control_status(requirement_ids, statuses: dict[str, str]) -> str:
    """A control is as bad as the worst requirement it covers (BUILD_SPEC 9.2 step 6)."""
    found = [statuses[r] for r in requirement_ids if r in statuses]
    if not found:
        return 'not_applicable'
    if all(s == 'pending_commission' for s in found):
        return 'pending_commission'
    return worst(s for s in found if s != 'pending_commission')
