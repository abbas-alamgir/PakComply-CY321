"""Risk scoring unit tests (BUILD_SPEC 9.4)."""
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.compliance import risk


def tenant(**flags):
    base = dict(handles_critical=False, handles_sensitive=False, processes_biometric_data=False,
                handles_children=False, size='', approx_data_subjects='')
    return SimpleNamespace(**{**base, **flags})


def req(tier='T2', area='governance'):
    return SimpleNamespace(penalty_tier=tier, area=area)


class ImpactTests(SimpleTestCase):
    def test_follows_the_penalty_tier(self):
        for tier, expected in (('T1', 1), ('T2', 2), ('T3', 3), ('T4', 4), ('T5', 5), ('', 1)):
            self.assertEqual(risk.impact(tier, 'governance', tenant()), expected, tier)

    def test_critical_data_raises_security_gaps_to_5(self):
        self.assertEqual(risk.impact('T2', 'security', tenant(handles_critical=True)), 5)

    def test_sensitive_data_raises_to_4(self):
        self.assertEqual(risk.impact('T2', 'security', tenant(handles_sensitive=True)), 4)

    def test_data_class_does_not_raise_unrelated_areas(self):
        self.assertEqual(risk.impact('T1', 'governance', tenant(handles_critical=True)), 1)


class LikelihoodAndExposureTests(SimpleTestCase):
    def test_likelihood(self):
        self.assertEqual(risk.likelihood('fail'), 3)
        self.assertEqual(risk.likelihood('partial'), 2)
        self.assertEqual(risk.likelihood('needs_evidence'), 2)
        self.assertEqual(risk.likelihood('pass'), 1)
        self.assertEqual(risk.likelihood('pass', mismatch=True), 3)

    def test_exposure_adds_and_caps(self):
        self.assertEqual(risk.exposure(tenant()), Decimal('1.0'))
        self.assertEqual(risk.exposure(tenant(), public=True), Decimal('1.2'))
        self.assertEqual(risk.exposure(tenant(handles_children=True)), Decimal('1.2'))
        self.assertEqual(risk.exposure(tenant(size='1000+')), Decimal('1.1'))
        self.assertEqual(risk.exposure(tenant(approx_data_subjects='>100k')), Decimal('1.1'))
        full = tenant(handles_children=True, size='1000+')
        self.assertEqual(risk.exposure(full, public=True), Decimal('1.5'))


class ScoreTests(SimpleTestCase):
    def test_maximum_score_is_22_5(self):
        r = risk.score(req('T5'), 'fail', tenant(handles_children=True, size='1000+'), public=True)
        self.assertEqual(r.score, Decimal('22.5'))
        self.assertEqual(r.band, 'critical')

    def test_band_boundaries(self):
        cases = [('12', 'critical'), ('11.9', 'high'), ('8', 'high'), ('7.9', 'medium'), ('4', 'medium'),
                 ('3.9', 'low'), ('0', 'low')]
        for value, band in cases:
            self.assertEqual(risk.band(Decimal(value)), band, value)

    def test_score_rounds_to_one_decimal(self):
        r = risk.score(req('T3'), 'partial', tenant(size='1000+'))  # 3 * 2 * 1.1
        self.assertEqual(r.score, Decimal('6.6'))
        self.assertEqual(r.band, 'medium')

    def test_priority_follows_the_band(self):
        self.assertEqual(risk.PRIORITY['critical'], ('p1', 14))
        self.assertEqual(risk.PRIORITY['high'], ('p1', 14))
        self.assertEqual(risk.PRIORITY['medium'], ('p2', 45))
        self.assertEqual(risk.PRIORITY['low'], ('p3', 90))


class AggregateTests(SimpleTestCase):
    def test_weighted_score_with_partial_results(self):
        t = tenant()
        partial = risk.score(req('T3'), 'partial', t)      # 3*2*1.0 = 6.0, max 9.0
        passing = risk.score(req('T2'), 'pass', t)         # max 6.0, counts nothing lost
        pending = risk.score(req('T5'), 'needs_evidence', t)
        items = [('partial', partial), ('pass', passing), ('pending_commission', pending)]
        # 100 * (1 - 6 / (9 + 6)) = 60
        self.assertEqual(risk.weighted_score(items), Decimal('60.00'))
        self.assertEqual(risk.readiness_pct([s for s, _ in items]), Decimal('50.00'))

    def test_needs_evidence_counts_as_not_passing(self):
        t = tenant()
        items = [('needs_evidence', risk.score(req('T2'), 'needs_evidence', t))]  # 4 of max 6
        self.assertEqual(risk.weighted_score(items), Decimal('33.33'))
        self.assertEqual(risk.readiness_pct(['needs_evidence']), Decimal('0.00'))

    def test_only_pending_gives_no_score(self):
        r = risk.score(req(), 'pending_commission', tenant())
        self.assertIsNone(risk.weighted_score([('pending_commission', r)]))
        self.assertIsNone(risk.readiness_pct(['pending_commission']))
