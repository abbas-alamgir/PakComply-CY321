# Phase 4 handoff: privacy operations

Built to BUILD_SPEC sections 6.9, 10.4 (alert records and email), 11 and 15 (Phase 4).

## Backend (`apps/privacy_ops`, migration `0001_initial`)

- **Models:** Breach, DataSubjectRequest (reference only, no requester identity), Alert (one row per
  de-duplication key, read state per user) and AlertPreference (email alert types; no row means all).
- **Clock engine** (`clocks.py`): durations and thresholds in `settings.PRIVACY_CLOCKS` (defaults in
  `DEFAULT_CLOCKS`): breach 72 h with alerts at 24/48/66/72 h; access and correction 30 days (+14 by
  extension); erasure 14 days; damage or distress (`object`) 21 days; other request types 30 days;
  commencement 6 months from `Framework.effective_date` (no clock while it is null). Each alert is raised once.
  `check_clocks` also writes T-CLK-BREACH-72 and T-CLK-DSR-* results.
- **Scheduling:** `python manage.py check_clocks` runs every clock for every organisation. Celery is not in the
  project yet, so schedule this command every 15 minutes (cron or Task Scheduler) until Celery beat is added.
  Clocks also run after every breach or request change and before each evaluation.
- **Breach manager:** past 72 hours without a timely notice, closing needs `delay_reason`. A closed breach cannot
  change. The description rejects obvious personal data (CNIC, email, mobile, card numbers).
  `GET /breaches/{id}/notification-draft` gives the 4 items of s.13(3) (DPO contact from
  `settings_json.dpo_contact` or the first DPO user); `POST .../approve` (admin or dpo) approves it.
- **DSR tracker:** due date set from the type; `POST /requests/{id}/extend` (access and correction only, once,
  before the deadline) needs a reason and the Commission notice time. Refusal needs one of the grounds in
  `REFUSAL_GROUNDS` (our reading of s.18 and s.22; check against the final Bill). Completion needs an outcome.
- **Alerts API:** `GET /alerts`, `POST /alerts/{id}/read`, `GET|PUT /alerts/preferences`. Email is sent only
  when `EMAIL_HOST` is set (`ALERT_EMAILS_ENABLED`). Only clock alerts are raised so far; the other alert
  types (check failed, mismatch, device stale, connector error, evidence expiring) belong to Phase 5.
- **Roles:** admin, dpo, engineer and auditor read; admin and dpo write. Employees get 403 (an empty alert list).
  Auditors get 403 on every write, including marking alerts read. Breaches and requests cannot be deleted (405).

## Frontend

`/breaches` (record, 72-hour clock, update, close, notification draft and approval) and `/requests` (log,
deadline clock, complete, refuse with a ground, extend). Shared `ClockBar` component. Strings in en and ur.

## "Done when" checks (`apps/privacy_ops/tests/test_phase4.py`)

- Frozen-time tests at 0%, 50%, 80% and over 100% raise exactly the expected alerts (breach and 3 request types).
- A breach past 72 hours cannot be closed without a delay reason.
- The notification draft contains all 4 items of s.13(3).

## Local results

Backend: 221 passed, 9 skipped (PostgreSQL only); ruff, bandit, `makemigrations --check` and the OpenAPI
check are clean. Frontend: 85 tests passed, tsc and oxlint clean, build OK.
