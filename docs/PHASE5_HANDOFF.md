# Phase 5 handoff: dashboard, PDF report, alerts

Built to BUILD_SPEC sections 10.2–10.4 and 15 (Phase 5).

## Backend

- **`apps/reporting`** (migration `0001_initial`):
  - `queries.py` holds the shared queries. The findings list (`/assessments/{id}/findings`), the dashboard and the
    PDF all use `ranked_findings` and `summary`, so their numbers match.
  - `GET /dashboard`: readiness, weighted score, status counts, top 10 risks, status by chapter, trend, integration
    health, device summary (stale after 14 days), mismatch count, open breaches and requests with clocks.
  - `POST /assessments/{id}/report` (`{"language": "en"|"ur"}`, admin or dpo), `GET /reports`,
    `GET /reports/{id}/download`. The report is stored in `MEDIA_ROOT/reports/` with its SHA-256 hash and page count.
    It is generated during the request: Celery is not in the project yet, so move `views.generate` to a task
    when it is.
  - `pdf.py` builds the 12 sections with fpdf2. The disclaimer is in every page footer. Fonts: Noto Sans and Noto
    Naskh Arabic in `backend/assets/fonts` (SIL Open Font License, `OFL.txt`). HarfBuzz (`uharfbuzz`) shapes Urdu and
    lays it out right to left. Rule titles stay in English in the Urdu report (the rulebook has no Urdu titles).
- **Alerts** (`apps/privacy_ops/system_alerts.py`): check changed pass→fail, device stale, connector error, evidence
  expiring within 30 days. New mismatches are raised by the rule engine (once per assessment and question). These
  run in `check_clocks` (schedule every 15 minutes) and after each evaluation. Email goes out only when `EMAIL_HOST`
  is set; each user picks email types at `/alerts/preferences`.
- New pinned dependencies: `fpdf2`, `uharfbuzz`.

## Frontend

`/dashboard` (tiles, stacked bar chart by chapter, top 10 risks, clocks, integration health), `/reports` (rewritten:
generate in English or Urdu, download, readiness trend), `/alerts` (list, mark read, email preferences). en and ur
strings. Auditors cannot mark alerts read or change preferences (server returns 403).

## "Done when" checks (`apps/reporting/tests/test_phase5.py`)

- The demo organisation's PDF contains all 12 section headings and the disclaimer on every page.
- Dashboard numbers (status counts, open findings, top risks, chapter totals, mismatches) match the findings list.
- An alert is emailed when SMTP is configured, and not otherwise.

## Local results

Backend: 230 passed, 9 skipped (PostgreSQL only); ruff, bandit, `makemigrations --check` and the OpenAPI check are
clean. Frontend: 89 tests passed, tsc and oxlint clean, build OK. The Urdu PDF was checked by eye (shaping and
right-to-left layout are correct).
