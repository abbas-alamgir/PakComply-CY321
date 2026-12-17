"""
The rulebook loader (BUILD_SPEC Section 7, Phase 1 "Done when": running the
loader twice changes nothing; unsafe conditions are rejected).
"""
import shutil
import tempfile
from pathlib import Path

import yaml
from django.test import TestCase

from apps.compliance.engine.registry import CHECK_REGISTRY
from apps.compliance.models import (
    Control,
    Framework,
    Question,
    RecommendationTemplate,
    Requirement,
    TestDefinition,
)
from apps.compliance.rulebook import RulebookError, default_seed_dir, load_rulebook, read_seed
from apps.inventory.models import DataCategory, ProviderRegion


class SeedCopyMixin:
    """Gives each test its own copy of backend/seed/ to modify."""

    def setUp(self):
        super().setUp()
        self.seed_dir = Path(tempfile.mkdtemp())
        for f in default_seed_dir().glob('*.yaml'):
            shutil.copy(f, self.seed_dir / f.name)

    def tearDown(self):
        shutil.rmtree(self.seed_dir, ignore_errors=True)
        super().tearDown()

    def edit(self, filename, change):
        path = self.seed_dir / filename
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
        change(data)
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')


class RealSeedTests(TestCase):
    """The committed seed files themselves."""

    @classmethod
    def setUpTestData(cls):
        cls.report = load_rulebook()

    def test_seed_files_are_valid(self):
        read_seed()  # raises RulebookError on any problem

    def test_everything_is_loaded(self):
        self.assertEqual(Framework.objects.get(code='PDPB-2023').version, '2023-draft.1')
        self.assertGreaterEqual(Requirement.objects.filter(active=True).count(), 67)
        self.assertTrue(60 <= Question.objects.filter(active=True).count() <= 80)
        self.assertEqual(Control.objects.filter(tenant__isnull=True).count(), 27)
        self.assertTrue(DataCategory.objects.filter(tenant__isnull=True, code='cnic', data_class='sensitive').exists())
        self.assertEqual(ProviderRegion.objects.get(provider='onprem', region='pk').country, 'PK')
        self.assertFalse(ProviderRegion.objects.filter(provider='aws', country='PK').exists())

    def test_loading_twice_changes_nothing(self):
        second = load_rulebook()
        self.assertFalse(second.changed, second.counts)
        self.assertEqual(Framework.objects.get(code='PDPB-2023').revision, 1)

    def test_every_rule_is_unverified_until_checked_against_the_bill(self):
        self.assertFalse(Requirement.objects.filter(verified=True).exists())

    def test_every_question_has_urdu_text(self):
        for q in Question.objects.all():
            with self.subTest(q.code):
                self.assertTrue(q.text_ur.strip())
                self.assertEqual(bool(q.help_text_en), bool(q.help_text_ur))

    def test_every_non_scope_rule_has_a_question_or_test_and_a_recommendation(self):
        for rule in Requirement.objects.filter(active=True).exclude(area='scope'):
            with self.subTest(rule.id):
                covered = rule.questions.exists() or TestDefinition.objects.filter(controls__requirements=rule).exists()
                self.assertTrue(covered, f'{rule.id} has no question and no test')
                self.assertTrue(RecommendationTemplate.objects.filter(requirement=rule).exists())

    def test_engine_checks_are_catalogued_with_their_functions(self):
        for code in CHECK_REGISTRY:
            with self.subTest(code):
                self.assertTrue(TestDefinition.objects.get(code=code).logic_ref)

    def test_each_question_has_its_own_questionnaire_test(self):
        for q in Question.objects.select_related('test'):
            with self.subTest(q.code):
                self.assertEqual((q.test.code, q.test.kind), (q.code, 'questionnaire'))

    def test_penalty_amounts_follow_the_tier(self):
        self.assertEqual(Requirement.objects.get(id='R-31.2').penalty_amount_usd, 1_000_000)
        self.assertEqual(Requirement.objects.get(id='R-9.2a').penalty_amount_usd, 50_000)
        self.assertIsNone(Requirement.objects.get(id='R-7.1').penalty_amount_usd)


class LoaderValidationTests(SeedCopyMixin, TestCase):
    def assertRejected(self, fragment):
        with self.assertRaises(RulebookError) as ctx:
            load_rulebook(self.seed_dir)
        self.assertTrue(any(fragment in p for p in ctx.exception.problems), ctx.exception.problems)
        # Nothing is written when the seed is invalid.
        self.assertFalse(Requirement.objects.exists())
        self.assertFalse(Question.objects.exists())

    def test_unsafe_condition_is_rejected(self):
        def change(d):
            d['rules'][0]['condition'] = "__import__('os').system('echo pwned')"
        self.edit('rulebook_pdpb_2023.yaml', change)
        self.assertRejected('invalid condition')

    def test_unknown_flag_in_condition_is_rejected(self):
        def change(d):
            d['questions'][0]['condition'] = 'handles_kittens'
        self.edit('questionnaire.yaml', change)
        self.assertRejected('invalid condition')

    def test_question_pointing_at_unknown_rule_is_rejected(self):
        def change(d):
            d['questions'][0]['requirement_ids'] = ['R-99.9']
        self.edit('questionnaire.yaml', change)
        self.assertRejected('unknown rule R-99.9')

    def test_control_pointing_at_unknown_test_is_rejected(self):
        def change(d):
            d['controls'][0]['tests'] = ['T-NOPE']
        self.edit('controls.yaml', change)
        self.assertRejected('unknown test T-NOPE')

    def test_missing_urdu_text_is_rejected(self):
        def change(d):
            d['questions'][0]['text_ur'] = ''
        self.edit('questionnaire.yaml', change)
        self.assertRejected('missing text_ur')

    def test_duplicate_rule_id_is_rejected(self):
        def change(d):
            d['rules'].append(dict(d['rules'][-1]))
        self.edit('rulebook_pdpb_2023.yaml', change)
        self.assertRejected('duplicate id')

    def test_engine_check_missing_from_catalogue_is_rejected(self):
        def change(d):
            d['tests'] = [t for t in d['tests'] if t['code'] != 'T-XB-01']
        self.edit('tests.yaml', change)
        self.assertRejected('engine check T-XB-01 is missing')

    def test_logic_ref_must_match_the_engine(self):
        def change(d):
            for t in d['tests']:
                if t['code'] == 'T-XB-01':
                    t['logic_ref'] = 'apps.compliance.engine.checks.s9_security.check_storage_encryption'
        self.edit('tests.yaml', change)
        self.assertRejected('does not match the engine')

    def test_all_problems_are_reported_together(self):
        def change(d):
            d['rules'][0]['applies_to'] = 'everyone'
            d['rules'][1]['area'] = 'nowhere'
        self.edit('rulebook_pdpb_2023.yaml', change)
        with self.assertRaises(RulebookError) as ctx:
            load_rulebook(self.seed_dir)
        self.assertGreaterEqual(len(ctx.exception.problems), 2)

    def test_dry_run_saves_nothing(self):
        load_rulebook(self.seed_dir, dry_run=True)
        self.assertFalse(Requirement.objects.exists())


class LoaderChangeTests(SeedCopyMixin, TestCase):
    def test_removed_items_are_deactivated_not_deleted(self):
        load_rulebook(self.seed_dir)

        def drop_rule(d):
            d['rules'] = [r for r in d['rules'] if r['id'] != 'R-27']
        self.edit('rulebook_pdpb_2023.yaml', drop_rule)

        def drop_question(d):
            d['questions'] = [q for q in d['questions'] if 'R-27' not in q['requirement_ids']]
        self.edit('questionnaire.yaml', drop_question)

        def drop_links(d):
            for c in d['controls']:
                c['requirements'] = [r for r in c['requirements'] if r != 'R-27']
        self.edit('controls.yaml', drop_links)

        def drop_rec(d):
            d['recommendations'] = [r for r in d['recommendations'] if r['rule'] != 'R-27']
        self.edit('recommendations.yaml', drop_rec)

        report = load_rulebook(self.seed_dir)
        self.assertTrue(report.revision_bumped)
        rule = Requirement.objects.get(id='R-27')
        self.assertFalse(rule.active)
        self.assertFalse(Question.objects.get(code='Q-RIG-11').active)
        self.assertFalse(TestDefinition.objects.get(code='Q-RIG-11').active)
        self.assertEqual(Framework.objects.get(code='PDPB-2023').version, '2023-draft.2')

    def test_changing_text_bumps_the_revision_once(self):
        load_rulebook(self.seed_dir)

        def change(d):
            d['rules'][4]['plain_text'] = 'Process personal data lawfully, fairly and transparently.'
        self.edit('rulebook_pdpb_2023.yaml', change)
        report = load_rulebook(self.seed_dir)
        self.assertTrue(report.revision_bumped)
        self.assertEqual(report.counts['rules']['updated'], 1)
        self.assertFalse(load_rulebook(self.seed_dir).changed)
        self.assertEqual(Framework.objects.get(code='PDPB-2023').revision, 2)

    def test_yaml_comments_do_not_bump_the_revision(self):
        load_rulebook(self.seed_dir)
        path = self.seed_dir / 'tests.yaml'
        path.write_text('# a new comment\n' + path.read_text(encoding='utf-8'), encoding='utf-8')
        self.assertFalse(load_rulebook(self.seed_dir).changed)
