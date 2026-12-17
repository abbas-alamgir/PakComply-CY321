# PakComply

An automated data protection compliance assessment and management tool for organisations in Pakistan.

PakComply checks an organisation against:

1. **Pakistan Personal Data Protection Bill (PDPB), 2023 (Draft)**
2. **PKCERT Mandatory Data Protection Measures for Organisations Handling PII (2025 Advisory)**

It connects read-only to cloud, identity and device systems, runs automated security checks (PDPB s.9), tracks statutory deadlines, and keeps tamper-evident evidence for auditors. Architecture and engineering rules are in [AGENTS.md](AGENTS.md).

**Course:** CY321 Secure Software Design · **Project ID:** 32101

## Project status

The full plan is in [docs/BUILD_SPEC.md](docs/BUILD_SPEC.md) (phases 0–9). Progress is tracked in [docs/PHASE0_HANDOFF.md](docs/PHASE0_HANDOFF.md) [docs/PHASE1_HANDOFF.md](docs/PHASE1_HANDOFF.md) and [docs/PHASE2_HANDOFF.md](docs/PHASE2_HANDOFF.md). How the rule engine, risk scoring and evidence vault work: [docs/architecture.md](docs/architecture.md).

| Phase | Scope | Status |
|---|---|---|
| 0. Foundation and repairs | Auth + MFA, roles, tenancy, PostgreSQL row-level security, audit log, safe condition evaluator, Vite proxy, CI | Built. Waiting for the first green CI run, which is the first time the row-level security tests run on PostgreSQL. |
| 1. Rulebook, scoping, questionnaire | YAML rulebook loader, onboarding, bilingual questionnaire, assessments, Rulebook page | Built. Waiting for green CI. |
| 2. Rule engine, risk, evidence | Findings ranked by risk, recommendations, tasks, exceptions, checklist, evidence upload, documents | Built. Waiting for green CI. |
| 3–9 | Inventory, privacy operations, reports, agent, connectors, auditor portal, hardening | Not started |

Sign-in, registration, MFA, invites, password reset, onboarding (scope), the questionnaire and the Rulebook page use the real Django API. The Findings, Checklist and Evidence pages also use the real API. The Overview, Reports and Integrations screens still show mock data in development until Phases 5 and 7.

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

Run the automated check pipeline (connectors → normalizer → test engine). Connectors still return sample data; live provider APIs come in Phase 7.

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
```

To run the row-level security tests locally, start `docker compose up -d` and run `pytest` with `DATABASE_URL` set as above. CI always runs the backend suite on both PostgreSQL and SQLite, plus ruff, bandit, pip-audit, migration and OpenAPI checks; the frontend job runs tsc, oxlint, Vitest, the build and `npm audit`.

## Known issues

- The Overview, Reports and Integrations screens show mock data until their endpoints exist (Phases 5 and 7), and their TypeScript types do not match the backend models yet (spec Section 18).
- Every rule is marked "Unverified" until someone checks it against the Bill text in `docs/legal/` (spec Section 7.1). The Urdu questionnaire text needs review by a native speaker.
- Connectors return sample data (spec Section 18; real connectors in Phase 7).
- Tenant deletion with evidence purge (spec Section 13.9) is not built. On PostgreSQL the append-only trigger blocks deleting a tenant that has evidence or audit-log rows; on SQLite there is no trigger, and the delete cascades.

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
