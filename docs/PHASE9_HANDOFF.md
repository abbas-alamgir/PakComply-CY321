# Phase 9 handoff: hardening, documentation, release

## Built

- `python manage.py seed_demo` (`backend/apps/portal/management/commands/seed_demo.py`): "Demo Fintech (Pvt) Ltd"
  exactly as Section 17: 6 activities, 4 data stores (AWS bucket in eu-west-1 tagged critical → T-XB-01 fails),
  5 vendors (one without a contract), a notice missing items (d) and (f), MFA "yes" answers vs 3 identity users
  without MFA (mismatch), 3 devices (one unencrypted), a breach at hour 50, two DSRs (one past 80%), one user per role.
  Options: `--reset`, `--password`, `--resources N` (load test), `--force` (DEBUG off). Tests: `portal/tests/test_seed_demo.py`.
- Production stack: `backend/Dockerfile` (gunicorn, non-root), `frontend/Dockerfile` + `frontend/nginx.conf`
  (HTTPS, security headers, `/api` proxy, `/media` blocked), `docker-compose.prod.yml` (db, redis, migrate, backend,
  worker, nginx), `deploy/prod.env.example`.
- Playwright E2E (`frontend/e2e/`, `npm run e2e`): wrong password, IT staff journey through dashboard/breaches/
  requests/devices, auditor write → 403. CI job `e2e` added.
- Load test `backend/scripts/load_test.py`. Backup `deploy/scripts/backup.sh`, drill `deploy/scripts/restore_drill.sh`
  (CI step after the PostgreSQL tests).
- Docs: `threat_model.md`, `security_requirements.md`, `pakcomply_privacy.md` (+ `frontend/public/privacy.html`,
  linked from sign-in), runbooks `deploy`, `backup_restore`, `key_rotation`, `incident_response`. README updated.

## Checks (2026-12-18, local)

Backend 340 passed, 9 skipped (SQLite); ruff, bandit clean; migrations and OpenAPI current.
Frontend tsc, oxlint clean; Vitest 98 passed; build OK. Playwright 3 passed.
Load test, 10,000 resources, 5 users × 40 requests, dev server + SQLite: p50 203 ms, p95 285 ms (target < 500 ms).

## Open

- Docker is not installed on the build machine: the production compose file and images are untested locally.
- The restore drill and the E2E job run only in CI (no local PostgreSQL); they have not run in CI yet.
- `mypy` is not configured (spec 13.10 lists it).
