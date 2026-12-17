"""
Risk scoring (BUILD_SPEC 9.4). The only place the formula lives; docs/architecture.md
describes it.

    impact (1-5)       from the penalty tier, raised for sensitive or critical data
    likelihood (1-3)   fail 3, partial 2, needs_evidence 2, pass 1; a mismatch forces 3
    exposure (1.0-1.5) +0.2 public, +0.2 children, +0.1 large scale, capped at 1.5
    risk_score = round(impact * likelihood * exposure, 1)       (maximum 22.5)
    band: >= 12 critical, >= 8 high, >= 4 medium, else low
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

TIER_IMPACT = {'T5': 5, 'T4': 4, 'T3': 3, 'T2': 2, 'T1': 1, '': 1}
LIKELIHOOD = {'fail': 3, 'partial': 2, 'needs_evidence': 2, 'pass': 1}  # nosec B105 - result names, not passwords
NOT_PASSING = frozenset({'fail', 'partial', 'needs_evidence'})
# Areas where holding sensitive or critical data raises the stakes of a gap (s.48(2), s.48(3)).
DATA_CLASS_AREAS = frozenset({'security', 'transfer', 'sensitive', 'breach', 'retention'})
LARGE_SIZES = frozenset({'251-1000', '1000+'})
LARGE_SUBJECTS = frozenset({'10k-100k', '>100k'})
MAX_EXPOSURE = Decimal('1.5')


@dataclass(frozen=True)
class Risk:
    impact: int
    likelihood: int
    exposure: Decimal
    score: Decimal
    band: str


def _round1(value: Decimal) -> Decimal:
    return value.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)


def impact(penalty_tier: str, area: str, tenant) -> int:
    value = TIER_IMPACT.get(penalty_tier, 1)
    if area in DATA_CLASS_AREAS:
        if tenant.handles_critical:
            value = max(value, 5)
        elif tenant.handles_sensitive or tenant.processes_biometric_data:
            value = max(value, 4)
    return value


def likelihood(status: str, mismatch: bool = False) -> int:
    return 3 if mismatch else LIKELIHOOD.get(status, 2)


def exposure(tenant, public: bool = False) -> Decimal:
    value = Decimal('1.0')
    if public:
        value += Decimal('0.2')
    if tenant.handles_children:
        value += Decimal('0.2')
    if tenant.size in LARGE_SIZES or tenant.approx_data_subjects in LARGE_SUBJECTS:
        value += Decimal('0.1')
    return min(value, MAX_EXPOSURE)


def band(score: Decimal) -> str:
    if score >= 12:
        return 'critical'
    if score >= 8:
        return 'high'
    if score >= 4:
        return 'medium'
    return 'low'


def score(requirement, status: str, tenant, *, mismatch: bool = False, public: bool = False) -> Risk:
    i = impact(requirement.penalty_tier, requirement.area, tenant)
    lk = likelihood(status, mismatch)
    e = exposure(tenant, public)
    s = _round1(Decimal(i * lk) * e)
    return Risk(i, lk, e, s, band(s))


def max_risk(risk: Risk) -> Decimal:
    """The worst this requirement could score: impact x 3 x exposure."""
    return _round1(Decimal(risk.impact * 3) * risk.exposure)


def readiness_pct(statuses: list[str]) -> Decimal | None:
    """Passing applicable requirements / applicable requirements, without pending_commission."""
    counted = [s for s in statuses if s != 'pending_commission']
    if not counted:
        return None
    return _round2(Decimal(100 * sum(1 for s in counted if s == 'pass')) / Decimal(len(counted)))


def weighted_score(items: list[tuple[str, Risk]]) -> Decimal | None:
    """100 x (1 - sum of risk of non-passing / sum of maximum risk), without pending_commission."""
    counted = [(s, r) for s, r in items if s != 'pending_commission']
    total = sum((max_risk(r) for _, r in counted), Decimal(0))
    if not total:
        return None
    lost = sum((r.score for s, r in counted if s in NOT_PASSING), Decimal(0))
    return _round2(Decimal(100) * (1 - lost / total))


def _round2(value: Decimal) -> Decimal:
    return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


# Recommendation priority and due date by band (BUILD_SPEC 9.5).
PRIORITY = {'critical': ('p1', 14), 'high': ('p1', 14), 'medium': ('p2', 45), 'low': ('p3', 90)}
