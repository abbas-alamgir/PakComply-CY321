# Phase 2 handoff (updated 2026-12-18)

Spec: docs/BUILD_SPEC.md Section 15 "Phase 2". How it works: docs/architecture.md.
Branch: `phase-2/rule-engine-evidence`, based on `phase-1/rulebook-scoping-questionnaire`.

## State

Built; every local check passes. Not signed off until CI is green (Phases 0 and 1 are
also still waiting for their first CI run).

- Backend: `pytest` 179 passed, 9 skipped (PostgreSQL-only); ruff, bandit,
  `makemigrations --check` and the OpenAPI check clean; docs/api/openapi.yaml regenerated.
- Frontend: Vitest 77 passed (9 files), tsc, oxlint and the build clean.

## "Done when" checks

| Check | Where it is proved |
|---|---|
| Seeded demo organisation gets ranked findings with risk bands and recommendations | `test_phase2_api.py::RuleEngineTests::test_demo_organisation_gets_ranked_findings_with_bands_and_recommendations` (built in the test; there is no `seed_demo` command yet, which is Phase 9) |
| Uploading evidence turns `needs_evidence` into `pass` | `EvidenceTests::test_uploading_evidence_turns_needs_evidence_into_pass` |
| Risk unit tests, including the weighted score with partial results | `test_risk.py` (`test_weighted_score_with_partial_results`) |
| Evidence cannot be changed or deleted | `EvidenceTests::test_evidence_cannot_be_changed_or_deleted` (API 405 + model refusal); PostgreSQL trigger via `APPEND_ONLY_TABLES` |
| CI is green | Open |

## Done

Backend:
- Models: Finding, Recommendation, Mismatch, TestException, Document, PolicyAcceptance
  (append-only, also in the PostgreSQL trigger list); Task gains `accepted_risk` and
  `exception`; Evidence gains requirement, assessment, task, title, uploaded_by.
- `apps/compliance/risk.py` (all of 9.4) and `apps/compliance/rule_engine.py` (9.2,
  including freshness, exceptions, mismatches, Commission-defined rules, tasks, recommendations).
- API in `apps/compliance/views_phase2.py` and `apps/evidence/views.py`: evaluate, findings,
  mismatches, recommendations, checklist, tasks, exceptions (+ approve by someone other than
  the requester, 12 months max), evidence (upload with content sniffing, list, signed 5-minute
  download), documents (draft edits, approve, accept). Role matrix and tenant isolation tested.

Frontend:
- Findings page (`/gaps`, nav "Findings"): Evaluate now, readiness and risk-weighted scores,
  ranked findings with band, recommendation and mismatch flag, task list with status changes
  (employees see only their tasks).
- Checklist page (`/checklist`): controls by area with status, owner, due date, evidence count.
- Evidence page: upload form, evidence list with SHA-256 and signed download, documents with
  create, approve and accept.
- Questionnaire: attach evidence on evidence-required answers.
- Nav: "Assessment checklist" renamed "Overview" (it is still the mock home page).

## Deviations from the spec

- Risk module is `apps/compliance/risk.py`, not `apps/assessments/risk.py` (there is no
  assessments app; assessments live in `apps/compliance`).
- "Raise impact for a data class the organisation holds" is applied to the security,
  transfer, sensitive, breach and retention areas (spec gives one example only).
- A Commission-defined requirement is `pending_commission` unless it passes, so it never
  shows `fail` (AGENTS.md rule 5).

## Open

- Push and run CI (Phases 0–2).
- Control owners and due dates come from open tasks; there is no per-tenant control owner field.
- Accepting a risk on a task needs an approved exception ID; the UI has no exception form yet
  (API only).
- The optional AI rewrite of recommendations (9.5) is not built.
- Urdu text for the new pages needs native-speaker review, like Phase 1.

## Next

Phase 3: ROPA inventory with CSV import/export, vendors and transfers, privacy policy analyzer,
data tests.
