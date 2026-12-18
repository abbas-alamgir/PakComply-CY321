# PakComply

An automated data protection compliance assessment and management tool for organisations in Pakistan.

PakComply checks an organisation against:

1. **Pakistan Personal Data Protection Bill (PDPB), 2023 (Draft)**
2. **PKCERT Mandatory Data Protection Measures for Organisations Handling PII (2025 Advisory)**

It connects read-only to cloud, identity and device systems, runs automated security checks (PDPB s.9), tracks statutory deadlines, and keeps tamper-evident evidence for auditors. Architecture and engineering rules are in [AGENTS.md](AGENTS.md).

**Course:** CY321 Secure Software Design · **Project ID:** 32101

## Project status

All ten phases of [docs/BUILD_SPEC.md](docs/BUILD_SPEC.md) are built. Each phase has a handoff note in `docs/PHASE*_HANDOFF.md`; the last one is [docs/PHASE9_HANDOFF.md](docs/PHASE9_HANDOFF.md). How the rule engine, risk scoring and evidence vault work: [docs/architecture.md](docs/architecture.md).

| Phase | Scope |
|---|---|
| 0. Foundation | Auth + MFA, roles, tenancy, PostgreSQL row-level security, audit log, safe condition evaluator, CI |
| 1. Rulebook and scoping | YAML rulebook loader, onboarding, bilingual questionnaire, assessments, Rulebook page |
| 2. Rule engine and evidence | Findings ranked by risk, recommendations, tasks, exceptions, checklist, write-once evidence, documents |
| 3. Inventory | ROPA, data stores, vendors, cross-border transfers, privacy notice analyzer |
| 4. Privacy operations | Breaches (72-hour clock), data subject requests (30/14/21-day clocks), 50%/80% alerts |
| 5. Dashboard and reports | Dashboard, PDF report, alert centre |
| 6. Scanner and agent | Website scanner, Windows agent, device checks, answer-vs-reality mismatches |
| 7. Connectors | Google Workspace, Microsoft 365, AWS; Celery scheduler, Run now, health and retries |
| 8. Portals | Auditor grants, public trust page, tenant export and deletion, AI rewording, macOS/Linux agents |
| 9. Hardening and release | `seed_demo`, production Docker + nginx, Playwright E2E, load test, restore drill, threat model, runbooks |

## Quick demo

```bash
cd backend
python manage.py migrate
python manage.py seed_demo        # creates "Demo Fintech (Pvt) Ltd" and prints one login per role
python manage.py runserver
cd ../frontend && npm run dev     # open http://localhost:5173 and sign in with a printed login
```

`seed_demo --reset` recreates the demo. `--password X` gives every demo account the same password (used by the E2E tests).

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.14, Django 6.1, Django REST Framework 3.18, drf-spectacular |
| Database | SQLite for quick local work; PostgreSQL 17 with row-level security for CI and production |
| Security | Session cookies + CSRF, Argon2 passwords, TOTP MFA (`pyotp`), MultiFernet-encrypted secrets, Django CSP |
| Frontend | React 19, TypeScript, Vite 8, TanStack Query, React Hook Form, Zod, Radix UI, Recharts |
| Languages | English and Urdu (right-to-left) via `react-i18next` |
| Testing | pytest + pytest-django, time-machine; Vitest, React Testing Library, MSW, axe-core |
| Quality | ruff, bandit, pip-audit, oxlint, npm audit, gitleaks (GitHub Actions) |
| Planned | Celery + Redis for scheduled jobs; S3-compatible write-once storage (MinIO) for evidence |

## Repository layout

```
.
├── backend/                  Django + Django REST Framework API
│   ├── config/settings/      base.py · dev.py · test.py · prod.py
│   ├── apps/
│   │   ├── core/             Security plumbing: RLS, crypto, middleware, permissions,
│   │   │                     audit helper, safe condition evaluator, health endpoints
│   │   ├── tenancy/          Tenant, User, Invite, AuditLog; auth and account API
│   │   ├── integrations/     Integration model + read-only connectors   (Layer 1)
│   │   ├── inventory/        Resources, snapshots, devices, data stores (Layers 2–3)
│   │   ├── compliance/       Frameworks, requirements, controls, tests, tasks,
│   │   │                     check engine and run_checks command       (Layers 4–5)
│   │   └── evidence/         Write-once SHA-256 evidence vault          (Layer 7)
│   ├── requirements/         base.txt · dev.txt · prod.txt (pinned)
│   └── pyproject.toml        pytest, coverage, ruff and bandit settings
├── frontend/                 React 19 + TypeScript + Vite
│   └── src/
│       ├── api/              Axios client for /api/v1 (CSRF), auth API
│       ├── auth/             Signed-in user hook, form helpers
│       ├── components/       Shared UI components (+ __tests__)
│       ├── views/            Screens; views/auth holds the sign-in pages (+ __tests__)
│       ├── i18n/             English / Urdu translations
│       ├── mocks/            MSW handlers (tests, and legacy screens in development)
│       └── styles/           Design tokens and shared primitives
├── deploy/postgres/          Creates the non-superuser database role the app uses
├── docker-compose.yml        PostgreSQL, Redis and MinIO for development
├── .github/workflows/ci.yml  Backend, frontend and secret-scan jobs
├── docs/
│   ├── BUILD_SPEC.md         Product specification and build phases
│   └── api/openapi.yaml      API contract (generated; CI checks it is current)
└── AGENTS.md                 Architecture and engineering rules
```

## Getting started

### Backend

Requires Python 3.14.

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements/dev.txt
cp .env.example .env              # then set DJANGO_SECRET_KEY
python manage.py migrate
python manage.py load_rulebook    # rules, questions, controls, tests from backend/seed/*.yaml
python manage.py runserver        # http://localhost:8000
```

`load_rulebook` upserts by ID, so running it again changes nothing unless the YAML changed (then it bumps the framework revision). Items removed from the YAML are deactivated, never deleted. `--check` validates the files and reports what would change, without saving.

This uses SQLite and an in-process cache. To work against PostgreSQL and Redis instead (needed to exercise row-level security):

```bash
docker compose up -d              # from the repository root
# in backend/.env:
#   DATABASE_URL=postgres://pakcomply:pakcomply-dev@localhost:5432/pakcomply
#   REDIS_URL=redis://localhost:6379/0
python manage.py migrate
```

The app connects as the `pakcomply` role, which is not a superuser and has no `BYPASSRLS`. PostgreSQL skips row-level security for superusers, so never point `DATABASE_URL` at the `postgres` user. `manage.py check --deploy` warns (`pakcomply.W001`) if it does.

`manage.py` uses `config.settings.dev` by default. Production uses `config.settings.prod`, which refuses to start without the variables marked required in `backend/.env.example`.

Run the sample check pipeline (connectors → normalizer → test engine) with built-in sample data. Live Google Workspace, Microsoft 365 and AWS connectors are set up on the Integrations page.

```bash
python manage.py run_checks --tenant "Tenant name"
```

| Code | Check | PDPB clause |
|---|---|---|
| `T-CLD-S3-ENC` | Cloud storage buckets encrypted at rest | s.9(2)(a) |
| `T-CLD-S3-PUBLIC` | Cloud storage public access blocked | s.9(2)(a) |
| `T-CLD-RDS-ENC` | Database volumes encrypted | s.9(2)(a) |
| `T-IDP-MFA-ALL` | MFA enabled on every account | s.9(2)(c) |
| `T-IDP-INACTIVE-90` | Accounts inactive for 90+ days removed | s.9(2)(c) |
| `T-DEV-DISK-ENC` | Laptop disk encryption on | s.9(2)(b) |
| `T-DEV-SCREENLOCK` | Laptop screen lock configured | s.9(2)(b) |
| `T-XB-01` | Critical personal data stored inside Pakistan | s.31(2) |

### API

Everything is under `/api/v1/`. Interactive docs: http://localhost:8000/api/v1/docs/ (schema at `/api/v1/schema/`, committed as [docs/api/openapi.yaml](docs/api/openapi.yaml)).

| Area | Endpoints |
|---|---|
| Health | `GET /healthz`, `GET /readyz` (database and cache) |
| Auth | `auth/csrf`, `auth/register-org`, `auth/login`, `auth/mfa/verify`, `auth/logout`, `auth/me`, `auth/mfa/setup`, `auth/mfa/confirm`, `auth/password/reset`, `auth/password/reset/confirm`, `auth/invite/accept` |
| Organisation | `org`, `users` (+ `deactivate`), `invites` (+ `revoke`), `audit-log` |
| Scoping | `GET`/`PUT org/scope`, `GET org/applicable-rules` |
| Rules | `GET rulebook` (definitions, drafting notes), `GET rules` (`?area=`, `?applicable=true`), `GET rules/{rule_id}` |
| Results | `POST assessments/{id}/evaluate`, `GET assessments/{id}/findings` (`?all=true`), `.../mismatches`, `.../recommendations`, `GET checklist` |
| Work | `GET`/`POST tasks`, `GET`/`PATCH tasks/{id}`, `GET`/`POST exceptions`, `POST exceptions/{id}/approve` |
| Evidence and documents | `GET`/`POST evidence` (multipart), `GET evidence/{id}`, `GET evidence/{id}/download` (5-minute link); `GET`/`POST documents`, `GET`/`PATCH`/`DELETE documents/{id}` (drafts only), `POST documents/{id}/approve`, `POST documents/{id}/accept` |
| Assessments | `GET`/`POST assessments`, `GET assessments/{id}`, `POST assessments/{id}/complete`, `GET assessments/{id}/questions`, `PUT assessments/{id}/answers/{question_code}` |
| Platform | `status/`, `categories/` |

Errors always have the shape `{"error": {"code", "message", "fields"}}`. Admins and DPOs must set up MFA before any other endpoint answers (`mfa_setup_required`).

### Frontend

Requires Node.js 20.19+ or 22.12+ (CI uses 24).

```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

Start the backend first. Vite proxies `/api/v1` to Django on port 8000, so the browser sees one origin and the session and CSRF cookies work. Open http://localhost:5173, choose **Register your organisation**, and you become its first admin; the app then asks you to set up an authenticator app. Password-reset and invite emails print in the Django console during development.

In development, MSW serves mock data for the older `/api/*` paths that have no Django endpoint yet. Set `VITE_MOCK_LEGACY_API=false` to turn that off. Production builds never include the mocks.

## Testing

```bash
cd backend  && pytest             # SQLite; the row-level security tests are skipped
cd frontend && npm test
cd frontend && npm run e2e        # Playwright: starts Django on a throwaway SQLite DB with seed_demo
```

Load test (dashboard p95 < 500 ms with 10,000 resources): `python manage.py seed_demo --reset --resources 10000`, start the server, then `python scripts/load_test.py --email it@demofintech.pk --password <printed>`.

## Production

`docker compose -f docker-compose.prod.yml up -d --build` runs PostgreSQL, Redis, the Django API (gunicorn), a Celery worker and nginx with HTTPS. Step by step: [docs/runbooks/deploy.md](docs/runbooks/deploy.md). Backups and the restore drill: [docs/runbooks/backup_restore.md](docs/runbooks/backup_restore.md). Security: [docs/threat_model.md](docs/threat_model.md), [docs/security_requirements.md](docs/security_requirements.md). PakComply's own privacy notice: [docs/pakcomply_privacy.md](docs/pakcomply_privacy.md).

To run the row-level security tests locally, start `docker compose up -d` and run `pytest` with `DATABASE_URL` set as above. CI always runs the backend suite on both PostgreSQL and SQLite, plus ruff, bandit, pip-audit, migration and OpenAPI checks; the frontend job runs tsc, oxlint, Vitest, the build and `npm audit`.

## Known issues

- Every rule is marked "Unverified" until someone checks it against the Bill text (spec Section 7.1). The Urdu text needs review by a native speaker.
- The PDPB is still a draft. Rules that wait for the Commission show "pending Commission".
- macOS/Linux agent binaries must be built on each OS; macOS signing needs a Developer ID.
- The production Docker files have not been run on this team's machines yet (no Docker here); CI covers PostgreSQL, the restore drill and E2E.
- `mypy` is not set up yet; ruff, bandit and tsc are.

## Contributing

1. Read [AGENTS.md](AGENTS.md) first. Every change needs tests, no secrets in code, and permissions must be checked on the server.
2. Create a branch from `main`, for example `feat/dsr-clock` or `fix/msw-dev-only`.
3. Run the backend and frontend tests, `ruff check .` and `npm run lint` before you push.
4. Open a pull request into `main` and ask a teammate to review it.

After pulling changes that add migrations, run `python manage.py migrate`. If migrations were regenerated, delete `backend/db.sqlite3` first.

CI must be green before a pull request is merged.

## Team

| Name | Student ID |
|---|---|
| Abbas Alamgir | 2024004 |
| Ehtisham ul Hassan | 2024152 |
| Muhammad Danish | 2024372 |
| Ahmad Ali Khan | 2024063 |

Project report: [Overleaf](https://www.overleaf.com/1281338199shxvtdymbvtt#e55580)
