# Architecture notes

## Rule engine (`backend/apps/compliance/rule_engine.py`, BUILD_SPEC 9.2)

`POST /api/v1/assessments/{id}/evaluate` rebuilds one Finding per applicable requirement:

1. Applicable requirements: `applies_to` and `condition_expr` against the tenant flags.
2. Results: the latest automatic result per (test, resource) of each test mapped to the
   requirement through its controls, plus the questionnaire result of each applicable question.
   `not_applicable` results and results covered by an active, approved TestException are ignored.
3. A question with `auto_check_test_code` uses the automatic result when it is current (newer than
   the test's `freshness_hours`); otherwise the answer is used.
4. Status = worst of `fail > partial > needs_evidence > pass`. No results at all = `needs_evidence`.
   `pending_commission` only when every result is pending. A Commission-defined requirement is
   `pending_commission` unless it passes (it never reports `fail`).
5. An answer better than the observed check creates a Mismatch (likelihood forced to 3); an answer
   worse than the check adds a "please confirm" note.
6. A control's checklist status is the worst status of the requirements it covers.

Each fail or partial finding gets one open remediation Task (an existing open task for the same
requirement is kept). Recommendations come from `seed/recommendations.yaml`; placeholders such as
`{store_name}` are filled from failing resources or a neutral default.

## Risk scoring (`backend/apps/compliance/risk.py`, BUILD_SPEC 9.4)

| Factor | Rule |
|---|---|
| Impact 1–5 | Penalty tier T1–T5 → 1–5. In the security, transfer, sensitive, breach and retention areas, critical data raises it to 5, sensitive or biometric data to at least 4. |
| Likelihood 1–3 | fail 3, partial 2, needs_evidence 2, pass 1; a mismatch forces 3. |
| Exposure 1.0–1.5 | +0.2 public exposure (failing public-access or website check), +0.2 children's data, +0.1 large scale (251+ staff or 10,000+ data subjects); capped at 1.5. |

- `risk_score = round(impact × likelihood × exposure, 1)`, maximum 22.5.
- Bands: ≥ 12 critical, ≥ 8 high, ≥ 4 medium, otherwise low.
- `readiness_pct` = passing / applicable requirements, without `pending_commission`.
- `weighted_score` = 100 × (1 − Σ risk of non-passing / Σ maximum risk), where maximum risk is
  impact × 3 × exposure; `pending_commission` requirements are left out of both sums.
- Recommendation priority and due date: critical or high → p1, 14 days; medium → p2, 45 days;
  low → p3, 90 days.

Not yet applied: "a pass whose newest evidence is over 12 months old = likelihood 1" — passing
requirements already count as 1, and evidence age starts to matter with continuous monitoring.

## Evidence vault (`backend/apps/evidence/`, BUILD_SPEC 10.1)

- Upload: PDF, PNG, JPEG or DOCX up to 20 MB; the type is read from the file's first bytes (and
  the zip contents for DOCX), never from the name. SHA-256, capture time and `retention_until`
  (3 years, or `settings_json.evidence_retention_days`) are stored.
- Write-once: no update or delete route (405), the model refuses both, and on PostgreSQL a trigger
  blocks UPDATE and DELETE. Policy acceptances are append-only in the same way.
- Files live under `MEDIA_ROOT`, which no URL serves. Downloads go through
  `GET /evidence/{id}/download`, which returns a signed link valid for 5 minutes and only for the
  same user; every download is audited.
- Attaching evidence to a questionnaire answer re-scores it, so a "yes" that was
  `needs_evidence` becomes `pass`.
