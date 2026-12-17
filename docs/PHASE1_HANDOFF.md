# Phase 1 handoff (updated 2026-12-18)

Spec: docs/BUILD_SPEC.md (v2), Section 15 "Phase 1: Rulebook, scoping, questionnaire".
Rules: AGENTS.md. Phase 0 status: docs/PHASE0_HANDOFF.md.

## State

Phase 1 is built and passes every local check. It is not signed off until CI is green
on GitHub. Phase 0 is in the same position: the PostgreSQL row-level security tests
have still never run, and they now also cover the new tenant tables (Assessment, Answer).

Last local results (2026-12-18):
- Backend: `pytest` 137 passed, 9 skipped (PostgreSQL-only), ruff clean, bandit clean,
  `makemigrations --check` clean, `spectacular --validate --fail-on-warn` clean and
  docs/api/openapi.yaml regenerated.
- Frontend: Vitest 61 passed (8 files), tsc clean, oxlint clean, build OK.
- `load_rulebook` run twice on the dev database: the second run reports "Nothing changed".
- Live response shapes of every Phase 1 endpoint checked against the TypeScript types
  in frontend/src/api/compliance.ts (Django test client, rolled back).

## "Done when" checks

| Check | Where it is proved |
|---|---|
| "processor, no children" hides controller-only and child rules | `test_phase1_api.py::test_processor_without_children_hides_controller_and_child_rules` |
| Answering the questionnaire produces TestResults | `test_phase1_api.py::test_answers_produce_test_results` (+ changing an answer updates its result) |
| Condition evaluator unit tests, including unsafe expressions | `apps/core/tests/test_conditions.py`, `test_rulebook.py::test_unsafe_condition_is_rejected` |
| Running the loader twice changes nothing | `test_rulebook.py::test_loading_twice_changes_nothing`, plus the dev database run above |
| CI is green | Open: needs a push |

## Done

Backend:
- Seed files in backend/seed/: `rulebook_pdpb_2023.yaml` (67 rules, definitions, drafting
  notes, penalty tiers), `questionnaire.yaml` (78 questions, English and Urdu, 11 groups),
  `controls.yaml`, `tests.yaml`, `recommendations.yaml`, `data_categories.yaml`,
  `region_country_map.yaml`.
- `apps/compliance/rulebook.py` + `manage.py load_rulebook [--check] [--seed-dir]`: validates
  everything first and reports all problems together; upserts by ID; deactivates removed
  items instead of deleting; bumps the framework revision only when content changes
  (YAML comments do not count); runs under `rls_bypass` for the global rows.
- Models: Framework (revision, content hash, Urdu name, definitions, drafting notes),
  Requirement (spec 6.2 fields, verification, active), TestDefinition (freshness, active),
  TestResult (assessment, source), Assessment, Question, Answer; Tenant scoping fields
  (`pakistan_presence`, `personal_use_only`, derived `in_scope`, `onboarded_at`).
- Engine test codes renamed to the spec codes (`T-CLD-S3-ENC`, `T-IDP-MFA-ALL`, ...) with a
  data migration that keeps existing results and task references.
- `apps/compliance/questionnaire.py`: answer -> result mapping (spec 8.2 table), answer
  validation, start (copies answers from the last completed assessment), save, complete
  (freezes).
- API (`apps/compliance/views.py`, `urls.py`): `org/scope`, `org/applicable-rules`,
  `rulebook`, `rules`, `rules/{rule_id}`, `assessments`, `assessments/{id}`,
  `.../complete`, `.../questions`, `.../answers/{question_code}`. Scope changes, starts,
  completions and answers are audited. Role matrix tested with positive and negative cases;
  auditors get 403 on every write; another tenant's assessment is a 404.

Frontend (this session):
- Onboarding page (`/onboarding`, nav "Scope"): the spec 8.1 questions, saves the scope,
  shows "N of M rules apply" by area, or explains why the Bill does not apply.
  Administrators and DPOs of an unscoped organisation are sent here from `/`.
- Questionnaire page (`/questionnaire`): start an assessment (with a link to onboarding
  if scoping is missing), groups as vertical tabs with answered/total, overall progress
  bar, answers save on click, "not applicable" waits for a reason before saving, result
  badge per question, rule links into the Rulebook, complete with confirmation (freezes),
  read-only for engineer and auditor, a clear message for employees (403).
- Rulebook page (`/rulebook`): framework version and verification summary, rules table
  with search, area filter and "only rules that apply to us", "Unverified" /
  "Applies to you" / "Set by the Commission" labels, a details drawer (also opened by
  `?rule=R-x.y`), Definitions and Drafting notes tabs. Urdu text used where the data has it.
- `ResultBadge` component; `StatusBadge` takes an optional `label`.
- Shared primitives added to `ui.module.css`: segmented tabs (also used by
  IntegrationsView now) and a progress bar. AGENTS.md 6.1 updated.
- en/ur strings for onboarding, questionnaire, rulebook, results and all 13 areas.
- Tests: `src/views/__tests__/phase1.test.tsx` (23 tests, axe on all three pages, Urdu/RTL)
  and an App test for the onboarding redirect.
- Fixed the OpenAPI check that would have failed CI: enum name collision for the two
  `role` fields (`ENUM_NAME_OVERRIDES`) and operationId collisions on the list views.

## Open

- Push and get CI green (Phases 0 and 1). The RLS tests run for the first time there.
- Rules are all `verified: false`. A person must check each against the Bill text in
  docs/legal/ (spec 7.1). docs/legal/ does not exist yet.
- The Urdu questionnaire and UI text needs review by a native speaker.
- The legacy "Assessment checklist" home page (`/`) still runs on MSW mock data. The
  Phase 2 checklist and dashboard replace it.
- Evidence attachment on answers: a "yes" on an evidence-required question stays
  `needs_evidence` until evidence upload exists (Phase 2).
- `readiness_pct` and `weighted_score` stay empty until the Phase 2 rule engine and risk
  module.
- Spec deviation still to confirm with the owner (from Phase 0): MSW serves the legacy
  `/api/*` screens in development.

## Next

Phase 2: rule engine (spec 9.2), risk scoring, recommendations, findings page, tasks,
TestExceptions, checklist, documents, policy acceptance, evidence upload with hashing.
