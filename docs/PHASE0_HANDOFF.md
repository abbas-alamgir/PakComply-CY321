# Phase 0 handoff (updated 2026-12-16)

Spec: docs/BUILD_SPEC.md (v2). Rules: AGENTS.md. Phase 0 = spec Section 15.

## State

Phase 0 is built. It is not signed off until CI has run green on GitHub, because the
row-level security tests (apps/core/tests/test_rls.py) only run on PostgreSQL and have
never run yet (no local PostgreSQL on this machine).

Last local results:
- Backend: `pytest` 83 passed, 9 skipped (the PostgreSQL-only tests), ruff clean,
  bandit clean (3 false positives marked `# nosec` with reasons), pip-audit clean,
  `makemigrations --check` clean, OpenAPI schema current.
- Frontend: Vitest 37 passed (7 files), tsc clean, oxlint clean, build OK
  (sign-in bundle 419 kB, signed-in screens lazy-loaded), npm audit 0 vulnerabilities.
- End to end through the Vite proxy against Django: register -> admin blocked with
  mfa_setup_required -> MFA setup (QR, confirm, 10 recovery codes) -> access -> logout -> 401.
  This left a "Smoke Test Org" tenant in backend/db.sqlite3 (dev data only).

## Done
Backend (earlier sessions): safe condition evaluator, MultiFernet crypto, PostgreSQL RLS
policies + append-only triggers, request ID / session timeout / RLS middleware, JSON logs
with secret redaction, audit helper, permissions + MFA gate, error format, cursor
pagination, health endpoints, auth API (register, login, lockout, TOTP MFA, recovery
codes, password reset, invites, users, org, audit log), status renames, encrypted
connector credentials, T-XB-01 on all data-store kinds, pinned requirements, Django 6.1.4.

This session:
- Frontend auth: AuthLayout, TextField/FormError (src/auth/forms.tsx), applyProblem
  (src/auth/problem.ts), useMe/useSetMe (src/auth/useMe.ts), pages in src/views/auth/
  (Login + MFA step + recovery code, Register, Forgot, Reset, Accept invite, MFA setup).
- App.tsx: auth gate (signed out -> public routes; mfa_setup_required -> forced MFA setup;
  otherwise app with role from the server). Query cache per mount; sign-out drops cached data.
- TopNav: role picker removed; shows name, role, language toggle, Sign out.
- en/ur strings under `auth`; role labels no longer mention "reviewer".
- MSW node server in src/test/setup.ts; the 4 IntegrationsView tests pass (2 had stale queries).
- main.tsx: MSW 3 option is `onUnhandledFrame` (not onUnhandledRequest).
- npm audit fix (react-router-dom 7.18.8, follow-redirects 1.16.3).
- deploy/postgres/init-app-role.sh: app role NOSUPERUSER NOBYPASSRLS CREATEDB.
- rls.role_bypasses_rls() + deploy check pakcomply.W001 + guard test.
- docker-compose.yml (postgres 17, redis 7, minio), .github/workflows/ci.yml
  (backend on PostgreSQL and SQLite, ruff, bandit, pip-audit, migrations, schema diff;
  frontend tsc, oxlint, vitest, build, npm audit; gitleaks).
- README rewritten; spec Section 18 wording fixed; AGENTS.md design notes updated.

## Open
- Push and get CI green (first real run of the RLS tests). Fix whatever PostgreSQL shows.
- Spec deviation to confirm with the owner: MSW still serves the legacy /api/* screens in
  development (spec says tests only) until Phase 1-2 endpoints exist.
  `VITE_MOCK_LEGACY_API=false` turns it off.
- Section 18 items that belong to later phases: connector sample data (Phase 7), the rest of
  the Section 12 API and the frontend data model (Phases 1-2).
- No Celery yet (inline path is the default; Celery arrives with the first scheduled job).
- Vitest sometimes fails on a cold start with "failed to find the runner" /
  "reading 'config'"; a re-run passes. Watch for it in CI.

## Next
Phase 1: YAML rulebook + `load_rulebook`, onboarding/scoping UI, bilingual questionnaire,
Assessment model, Rulebook page (spec Section 15, Phase 1).
