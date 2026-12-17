"""
Rulebook loader (BUILD_SPEC Section 7 and Phase 1).

Reads the YAML files in ``backend/seed/``, validates all of them, and then
writes them in one transaction:

* rules -> Requirement, tests -> TestDefinition, controls -> Control,
  questions -> Question (+ one questionnaire TestDefinition each),
  recommendations -> RecommendationTemplate, data categories -> DataCategory,
  the region map -> ProviderRegion.

Running it twice changes nothing: rows are saved only when a value differs.
Rows that disappear from the YAML are deactivated, never deleted, because old
results point to them. When the content changes, the framework's revision is
bumped and its version becomes "<base_version>.<revision>".

Every problem is collected before anything is written, so a bad file never
leaves the database half-loaded.
"""
from __future__ import annotations

import hashlib
import importlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core import rls
from apps.core.conditions import ConditionError, validate_condition

from .models import (
    Control,
    Framework,
    Question,
    RecommendationTemplate,
    Requirement,
    TestDefinition,
)

SEED_FILES = {
    'rulebook': 'rulebook_pdpb_2023.yaml',
    'tests': 'tests.yaml',
    'controls': 'controls.yaml',
    'questionnaire': 'questionnaire.yaml',
    'recommendations': 'recommendations.yaml',
    'data_categories': 'data_categories.yaml',
    'regions': 'region_country_map.yaml',
}

APPLIES_TO = {'controller', 'processor', 'both'}
AREAS = {code for code, _ in Requirement.AREA_CHOICES}
PENALTY_TIERS = {code for code, _ in Requirement.PENALTY_TIER_CHOICES}
TEST_KINDS = {code for code, _ in TestDefinition.KIND_CHOICES} - {'questionnaire'}
SEVERITIES = {code for code, _ in TestDefinition.SEVERITY_CHOICES}
CONTROL_TYPES = {code for code, _ in Control.TYPE_CHOICES}
QUESTION_GROUPS = {code for code, _ in Question.GROUP_CHOICES}
ANSWER_TYPES = {code for code, _ in Question.ANSWER_TYPE_CHOICES}
EFFORTS = {code for code, _ in RecommendationTemplate.EFFORT_CHOICES}
DATA_CLASSES = {'ordinary', 'sensitive', 'critical'}


class RulebookError(Exception):
    """The seed files are invalid. ``problems`` lists every issue found."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__(f'{len(problems)} problem(s) in the rulebook seed files:\n- ' + '\n- '.join(problems))


def default_seed_dir() -> Path:
    return Path(settings.BASE_DIR) / 'seed'


# ---------------------------------------------------------------------------
# Reading and validation
# ---------------------------------------------------------------------------

@dataclass
class Seed:
    framework: dict[str, Any]
    penalty_tiers: dict[str, int | None]
    definitions: list[dict[str, Any]]
    drafting_notes: list[dict[str, Any]]
    rules: list[dict[str, Any]]
    tests: list[dict[str, Any]]
    controls: list[dict[str, Any]]
    questions: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    categories: list[dict[str, Any]]
    regions: dict[str, dict[str, str]]
    problems: list[str] = field(default_factory=list)

    def content_hash(self) -> str:
        """Hash of the loaded content (not the file bytes), so comments do not bump the version."""
        payload = {
            'framework': self.framework, 'penalty_tiers': self.penalty_tiers,
            'definitions': self.definitions, 'drafting_notes': self.drafting_notes,
            'rules': self.rules, 'tests': self.tests, 'controls': self.controls,
            'questions': self.questions, 'recommendations': self.recommendations,
            'categories': self.categories, 'regions': self.regions,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _read(seed_dir: Path, key: str, problems: list[str]) -> dict[str, Any]:
    path = seed_dir / SEED_FILES[key]
    if not path.exists():
        problems.append(f'{path.name}: file not found in {seed_dir}')
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
    except yaml.YAMLError as exc:
        problems.append(f'{path.name}: not valid YAML ({exc})')
        return {}
    if not isinstance(data, dict):
        problems.append(f'{path.name}: expected a mapping at the top level')
        return {}
    return data


def _list(data: dict[str, Any], key: str, filename: str, problems: list[str]) -> list[dict[str, Any]]:
    items = data.get(key, [])
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        problems.append(f'{filename}: "{key}" must be a list of mappings')
        return []
    return items


def _require(item: dict[str, Any], keys: tuple[str, ...], where: str, problems: list[str]) -> bool:
    missing = [k for k in keys if item.get(k) in (None, '', [])]
    if missing:
        problems.append(f'{where}: missing {", ".join(missing)}')
        return False
    return True


def _check_condition(expr: str, where: str, problems: list[str]) -> None:
    try:
        validate_condition(expr or '')
    except ConditionError as exc:
        problems.append(f'{where}: invalid condition "{expr}": {exc}')


def _duplicates(values: list[str]) -> set[str]:
    seen: set[str] = set()
    return {v for v in values if v in seen or seen.add(v)}


def read_seed(seed_dir: Path | None = None) -> Seed:
    """Read and validate every seed file. Raises RulebookError listing all problems."""
    seed_dir = Path(seed_dir or default_seed_dir())
    problems: list[str] = []

    book = _read(seed_dir, 'rulebook', problems)
    framework = book.get('framework') or {}
    if book and not _require(framework, ('code', 'name', 'base_version', 'status'), 'framework', problems):
        framework = {}
    penalty_tiers = book.get('penalty_tiers') or {}
    rules = _list(book, 'rules', SEED_FILES['rulebook'], problems)
    definitions = _list(book, 'definitions', SEED_FILES['rulebook'], problems)
    drafting_notes = _list(book, 'drafting_notes', SEED_FILES['rulebook'], problems)
    tests = _list(_read(seed_dir, 'tests', problems), 'tests', SEED_FILES['tests'], problems)
    controls = _list(_read(seed_dir, 'controls', problems), 'controls', SEED_FILES['controls'], problems)
    questions = _list(_read(seed_dir, 'questionnaire', problems), 'questions', SEED_FILES['questionnaire'], problems)
    recommendations = _list(
        _read(seed_dir, 'recommendations', problems), 'recommendations', SEED_FILES['recommendations'], problems,
    )
    categories = _list(
        _read(seed_dir, 'data_categories', problems), 'categories', SEED_FILES['data_categories'], problems,
    )
    regions = _read(seed_dir, 'regions', problems).get('regions') or {}

    # Rules
    for dup in _duplicates([str(r.get('id')) for r in rules]):
        problems.append(f'rules: duplicate id {dup}')
    for tier in penalty_tiers:
        if tier not in PENALTY_TIERS:
            problems.append(f'penalty_tiers: unknown tier {tier}')
    for r in rules:
        where = f'rule {r.get("id", "?")}'
        if not _require(r, ('id', 'ref', 'title', 'plain_text', 'applies_to', 'area'), where, problems):
            continue
        if r['applies_to'] not in APPLIES_TO:
            problems.append(f'{where}: applies_to must be one of {sorted(APPLIES_TO)}')
        if r['area'] not in AREAS:
            problems.append(f'{where}: unknown area "{r["area"]}"')
        if r.get('penalty_tier') and r['penalty_tier'] not in PENALTY_TIERS:
            problems.append(f'{where}: unknown penalty tier "{r["penalty_tier"]}"')
        for ct in r.get('check_types') or []:
            if ct not in Requirement.CHECK_TYPES:
                problems.append(f'{where}: unknown check type "{ct}"')
        _check_condition(r.get('condition', ''), where, problems)
    rule_ids = {str(r.get('id')) for r in rules}

    for d in definitions:
        _require(d, ('term', 'section', 'term_en', 'term_ur', 'text_en', 'text_ur'), f'definition {d.get("term", "?")}',
                 problems)
    for n in drafting_notes:
        _require(n, ('section', 'text_en', 'text_ur'), f'drafting note {n.get("section", "?")}', problems)

    # Tests
    from .engine.registry import CHECK_REGISTRY  # local import: the engine imports models too

    for dup in _duplicates([str(t.get('code')) for t in tests]):
        problems.append(f'tests: duplicate code {dup}')
    for t in tests:
        where = f'test {t.get("code", "?")}'
        if not _require(t, ('code', 'name', 'kind', 'target_type', 'severity'), where, problems):
            continue
        if t['kind'] not in TEST_KINDS:
            problems.append(f'{where}: unknown kind "{t["kind"]}"')
        if t['severity'] not in SEVERITIES:
            problems.append(f'{where}: unknown severity "{t["severity"]}"')
        logic_ref = t.get('logic_ref') or ''
        if logic_ref:
            fn = _resolve(logic_ref)
            if fn is None:
                problems.append(f'{where}: logic_ref "{logic_ref}" cannot be imported')
            elif CHECK_REGISTRY.get(t['code']) is not fn:
                problems.append(f'{where}: logic_ref does not match the engine registry entry for this code')
        elif t['code'] in CHECK_REGISTRY:
            problems.append(f'{where}: the engine implements this test, so it needs a logic_ref')
    for code in CHECK_REGISTRY:
        if code not in {t.get('code') for t in tests}:
            problems.append(f'engine check {code} is missing from {SEED_FILES["tests"]}')
    test_codes = {str(t.get('code')) for t in tests}

    # Controls
    for dup in _duplicates([str(c.get('code')) for c in controls]):
        problems.append(f'controls: duplicate code {dup}')
    for c in controls:
        where = f'control {c.get("code", "?")}'
        if not _require(c, ('code', 'name', 'type', 'requirements'), where, problems):
            continue
        if c['type'] not in CONTROL_TYPES:
            problems.append(f'{where}: unknown type "{c["type"]}"')
        for rid in c['requirements']:
            if rid not in rule_ids:
                problems.append(f'{where}: unknown rule {rid}')
        for code in c.get('tests') or []:
            if code not in test_codes:
                problems.append(f'{where}: unknown test {code}')

    # Questions
    for dup in _duplicates([str(q.get('code')) for q in questions]):
        problems.append(f'questions: duplicate code {dup}')
    for q in questions:
        where = f'question {q.get("code", "?")}'
        if not _require(q, ('code', 'group', 'requirement_ids', 'text_en', 'text_ur'), where, problems):
            continue
        if str(q['code']) in test_codes:
            problems.append(f'{where}: code clashes with a test code')
        if q['group'] not in QUESTION_GROUPS:
            problems.append(f'{where}: unknown group "{q["group"]}"')
        if q.get('answer_type', 'yes_no_partial_na') not in ANSWER_TYPES:
            problems.append(f'{where}: unknown answer_type "{q["answer_type"]}"')
        if q.get('answer_type') == 'choice' and not q.get('choices'):
            problems.append(f'{where}: a choice question needs choices')
        if bool(q.get('help_text_en')) != bool(q.get('help_text_ur')):
            problems.append(f'{where}: help text must be given in both English and Urdu')
        for rid in q['requirement_ids']:
            if rid not in rule_ids:
                problems.append(f'{where}: unknown rule {rid}')
        auto = q.get('auto_check_test_code')
        if auto and auto not in test_codes:
            problems.append(f'{where}: auto_check_test_code {auto} is not in {SEED_FILES["tests"]}')
        _check_condition(q.get('condition', ''), where, problems)

    # Recommendations
    for dup in _duplicates([str(r.get('rule')) for r in recommendations]):
        problems.append(f'recommendations: more than one for rule {dup}')
    for rec in recommendations:
        where = f'recommendation for {rec.get("rule", "?")}'
        if not _require(rec, ('rule', 'ref', 'text_en'), where, problems):
            continue
        if rec['rule'] not in rule_ids:
            problems.append(f'{where}: unknown rule')
        if rec.get('effort', 'medium') not in EFFORTS:
            problems.append(f'{where}: unknown effort "{rec["effort"]}"')
        if rec.get('test') and rec['test'] not in test_codes:
            problems.append(f'{where}: unknown test {rec["test"]}')

    # Data categories
    for dup in _duplicates([str(c.get('code')) for c in categories]):
        problems.append(f'data categories: duplicate code {dup}')
    for c in categories:
        where = f'data category {c.get("code", "?")}'
        if not _require(c, ('code', 'name', 'data_class'), where, problems):
            continue
        if c['data_class'] not in DATA_CLASSES:
            problems.append(f'{where}: unknown data_class "{c["data_class"]}"')

    # Regions
    if not isinstance(regions, dict):
        problems.append(f'{SEED_FILES["regions"]}: "regions" must map provider -> region -> country')
        regions = {}
    for provider, mapping in regions.items():
        if not isinstance(mapping, dict):
            problems.append(f'regions.{provider}: must map region -> country')
            continue
        for region, country in mapping.items():
            if not (isinstance(country, str) and len(country) == 2 and country.isupper()):
                problems.append(f'regions.{provider}.{region}: country must be a 2-letter ISO code')

    if problems:
        raise RulebookError(problems)
    return Seed(framework, penalty_tiers, definitions, drafting_notes, rules, tests, controls, questions,
                recommendations, categories, regions)


def _resolve(dotted: str):
    module_name, _, attr = dotted.rpartition('.')
    try:
        return getattr(importlib.import_module(module_name), attr)
    except (ImportError, AttributeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

@dataclass
class LoadReport:
    framework_version: str = ''
    revision_bumped: bool = False
    counts: dict[str, dict[str, int]] = field(default_factory=dict)

    def bump(self, kind: str, outcome: str, n: int = 1) -> None:
        self.counts.setdefault(kind, {'created': 0, 'updated': 0, 'unchanged': 0, 'deactivated': 0})
        self.counts[kind][outcome] += n

    @property
    def changed(self) -> bool:
        return self.revision_bumped or any(
            c['created'] or c['updated'] or c['deactivated'] for c in self.counts.values()
        )


def _upsert(model, lookup: dict[str, Any], values: dict[str, Any]) -> tuple[Any, str]:
    """Create, or update only the fields that differ. Returns (obj, created|updated|unchanged)."""
    obj = model.objects.filter(**lookup).first()
    if obj is None:
        return model.objects.create(**lookup, **values), 'created'
    changed = [name for name, value in values.items() if getattr(obj, name) != value]
    if not changed:
        return obj, 'unchanged'
    for name in changed:
        setattr(obj, name, values[name])
    obj.save()
    return obj, 'updated'


def _set_m2m(manager, wanted) -> bool:
    wanted_ids = {o.pk for o in wanted}
    if set(manager.values_list('pk', flat=True)) == wanted_ids:
        return False
    manager.set(wanted)
    return True


def _deactivate(queryset, report: LoadReport, kind: str) -> None:
    n = queryset.filter(active=True).update(active=False)
    if n:
        report.bump(kind, 'deactivated', n)


def load_rulebook(seed_dir: Path | None = None, *, dry_run: bool = False) -> LoadReport:
    """Validate and load the seed files. With ``dry_run``, validate and roll back."""
    seed = read_seed(seed_dir)
    report = LoadReport()
    with rls.rls_bypass(), transaction.atomic():
        _apply(seed, report)
        if dry_run:
            transaction.set_rollback(True)
    return report


def _apply(seed: Seed, report: LoadReport) -> None:
    from apps.inventory.models import DataCategory, ProviderRegion

    fw_data = seed.framework
    content_hash = seed.content_hash()
    framework = Framework.objects.filter(code=fw_data['code']).first()
    if framework is None:
        framework = Framework(code=fw_data['code'], revision=0)
    if framework.content_hash != content_hash:
        framework.revision += 1
        framework.content_hash = content_hash
        framework.loaded_at = timezone.now()
        report.revision_bumped = True
    framework.name = fw_data['name']
    framework.name_ur = fw_data.get('name_ur', '')
    framework.status = fw_data['status']
    framework.source_url = fw_data.get('source_url') or ''
    framework.effective_date = fw_data.get('effective_date')
    framework.version = f"{fw_data['base_version']}.{framework.revision}"
    framework.definitions_json = seed.definitions
    framework.drafting_notes_json = seed.drafting_notes
    if report.revision_bumped or framework._state.adding:
        framework.save()
    report.framework_version = framework.version

    # Rules
    requirements: dict[str, Requirement] = {}
    for order, r in enumerate(seed.rules):
        tier = r.get('penalty_tier') or ''
        req, outcome = _upsert(Requirement, {'id': r['id']}, {
            'framework': framework,
            'tenant': None,
            'ref': r['ref'],
            'section': r['ref'].split('(')[0],
            'title': r['title'],
            'plain_text': r['plain_text'],
            'applies_to': r['applies_to'],
            'condition_expr': r.get('condition') or '',
            'check_types': list(r.get('check_types') or []),
            'deadline_spec': r.get('deadline') or '',
            'penalty_tier': tier,
            'penalty_amount_usd': seed.penalty_tiers.get(tier) if tier else None,
            'penalty_spec': '',
            'commission_defined': bool(r.get('commission_defined', False)),
            'area': r['area'],
            'order': order,
            'legal_review_note': r.get('legal_review_note') or '',
            'active': True,
        })
        requirements[req.id] = req
        report.bump('rules', outcome)
    _deactivate(Requirement.objects.filter(framework=framework).exclude(id__in=requirements), report, 'rules')

    # Tests
    tests: dict[str, TestDefinition] = {}
    for t in seed.tests:
        test, outcome = _upsert(TestDefinition, {'code': t['code']}, {
            'name': t['name'],
            'kind': t['kind'],
            'target_type': t['target_type'],
            'logic_ref': t.get('logic_ref') or '',
            'schedule': t.get('schedule', 'daily'),
            'severity': t['severity'],
            'freshness_hours': int(t.get('freshness_hours', 24)),
            'remediation_text': t.get('remediation') or '',
            'active': True,
        })
        tests[test.code] = test
        report.bump('tests', outcome)

    # Questions, each with its own questionnaire test
    question_codes = []
    for order, q in enumerate(seed.questions):
        qtest, outcome = _upsert(TestDefinition, {'code': q['code']}, {
            'name': q['text_en'][:255],
            'kind': 'questionnaire',
            'target_type': 'question',
            'logic_ref': 'apps.compliance.questionnaire.result_for_answer',
            'schedule': 'on_answer',
            'severity': 'medium',
            'freshness_hours': 24 * 365,
            'remediation_text': '',
            'active': True,
        })
        report.bump('questionnaire_tests', outcome)
        question, outcome = _upsert(Question, {'code': q['code']}, {
            'framework': framework,
            'test': qtest,
            'group': q['group'],
            'order': order,
            'text_en': q['text_en'],
            'text_ur': q['text_ur'],
            'help_text_en': q.get('help_text_en') or '',
            'help_text_ur': q.get('help_text_ur') or '',
            'answer_type': q.get('answer_type', 'yes_no_partial_na'),
            'choices': list(q.get('choices') or []),
            'evidence_required': bool(q.get('evidence_required', False)),
            'auto_check_test_code': q.get('auto_check_test_code') or '',
            'condition_expr': q.get('condition') or '',
            'active': True,
        })
        if _set_m2m(question.requirements, [requirements[rid] for rid in q['requirement_ids']]) \
                and outcome == 'unchanged':
            outcome = 'updated'
        question_codes.append(question.code)
        report.bump('questions', outcome)
    _deactivate(Question.objects.filter(framework=framework).exclude(code__in=question_codes), report, 'questions')
    _deactivate(TestDefinition.objects.filter(kind='questionnaire').exclude(code__in=question_codes),
                report, 'questionnaire_tests')
    _deactivate(TestDefinition.objects.exclude(kind='questionnaire').exclude(code__in=tests), report, 'tests')

    # Controls (global)
    for c in seed.controls:
        control, outcome = _upsert(Control, {'code': c['code'], 'tenant': None}, {
            'name': c['name'],
            'description': c.get('description') or '',
            'type': c['type'],
        })
        m2m_changed = _set_m2m(control.requirements, [requirements[rid] for rid in c['requirements']])
        m2m_changed |= _set_m2m(control.tests, [tests[code] for code in c.get('tests') or []])
        report.bump('controls', 'updated' if m2m_changed and outcome == 'unchanged' else outcome)

    # Recommendation templates
    rec_codes = []
    for rec in seed.recommendations:
        code = f"REC-{rec['rule']}"
        _, outcome = _upsert(RecommendationTemplate, {'code': code}, {
            'requirement': requirements[rec['rule']],
            'test_code': rec.get('test') or '',
            'text_en': rec['text_en'],
            'text_ur': rec.get('text_ur') or '',
            'bill_reference': rec['ref'],
            'effort': rec.get('effort', 'medium'),
            'active': True,
        })
        rec_codes.append(code)
        report.bump('recommendations', outcome)
    _deactivate(RecommendationTemplate.objects.exclude(code__in=rec_codes), report, 'recommendations')

    # Data categories (global)
    cat_codes = []
    for c in seed.categories:
        _, outcome = _upsert(DataCategory, {'code': c['code'], 'tenant': None}, {
            'name': c['name'],
            'name_ur': c.get('name_ur') or '',
            'data_class': c['data_class'],
            'sensitive_type': c.get('sensitive_type') or '',
            'concerns_children': bool(c.get('concerns_children', False)),
            'active': True,
        })
        cat_codes.append(c['code'])
        report.bump('data_categories', outcome)
    _deactivate(DataCategory.all_objects.filter(tenant__isnull=True).exclude(code__in=cat_codes),
                report, 'data_categories')

    # Region map: plain reference data, nothing points at it, so stale rows are removed.
    wanted = set()
    for provider, mapping in seed.regions.items():
        for region, country in mapping.items():
            wanted.add((provider, region))
            _, outcome = _upsert(ProviderRegion, {'provider': provider, 'region': region}, {'country': country})
            report.bump('regions', outcome)
    stale = [r.pk for r in ProviderRegion.objects.all() if (r.provider, r.region) not in wanted]
    if stale:
        ProviderRegion.objects.filter(pk__in=stale).delete()
        report.bump('regions', 'deactivated', len(stale))


def ensure_loaded(seed_dir: Path | None = None) -> None:
    """Load the rulebook if the engine's tests are not in the database yet."""
    from .engine.registry import CHECK_REGISTRY

    if TestDefinition.objects.filter(code__in=list(CHECK_REGISTRY), active=True).count() < len(CHECK_REGISTRY):
        load_rulebook(seed_dir)
