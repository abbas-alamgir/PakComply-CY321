# PakComply

An automated data protection compliance assessment and management tool for organisations in Pakistan.

PakComply checks an organisation against:

1. **Pakistan Personal Data Protection Bill (PDPB), 2023 (Draft)**
2. **PKCERT Mandatory Data Protection Measures for Organisations Handling PII (2025 Advisory)**

It connects read-only to cloud, identity and device systems, runs automated security checks (PDPB s.9), tracks statutory deadlines, and keeps tamper-evident evidence for auditors. Architecture and engineering rules are in [AGENTS.md](AGENTS.md).

**Course:** CY321 Secure Software Design · **Project ID:** 32101

## Project status

| Phase | Scope | Status |
|---|---|---|
| 0. Foundation | Tenants, users, audit log, frameworks, requirements, controls, scoping flags | Models done. Rulebook loader not started. |
| 1. Security safeguards (s.9) | Connectors, normalizer, resource store, automated checks, auto-created tasks | In progress. 8 checks done (target 15–20). Connectors return sample data, not live provider APIs yet. |
| 2. Privacy operations | ROPA, notices, consent ledger, DSR deadlines, 72-hour breach clock | Not started |

The dashboard UI (assessment, gaps, evidence, reports, integrations) exists but still uses mock data. The REST API endpoints for these screens are not built yet.

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.14, Django 6.1, Django REST Framework 3.18 |
| Database | SQLite in development. PostgreSQL with row-level security planned for production. |
| Frontend | React 19, TypeScript, Vite 8, TanStack Query, React Hook Form, Zod, Radix UI, Recharts |
| Languages | English and Urdu (right-to-left) via `react-i18next` |
| Testing | Django test runner; Vitest, React Testing Library and axe-core |
| Planned | Celery + Redis for scheduled jobs; write-once object storage for evidence |

## Repository layout

```
.
├── backend/                  Django + Django REST Framework API
│   ├── config/               Project configuration
│   │   ├── settings/         base.py · dev.py · prod.py
│   │   ├── urls.py
│   │   └── wsgi.py / asgi.py
│   ├── apps/
│   │   ├── core/             Tenant-scoped managers, health endpoints, test fixtures
│   │   ├── tenancy/          Tenant, User, AuditLog                     (Phase 0)
│   │   ├── integrations/     Integration model + read-only connectors   (Layer 1)
│   │   ├── inventory/        Resources, snapshots, devices, data stores (Layers 2–3)
│   │   ├── compliance/       Frameworks, requirements, controls, tests, tasks,
│   │   │                     check engine and run_checks command       (Layers 4–5)
│   │   └── evidence/         Write-once SHA-256 evidence vault          (Layer 7)
│   ├── requirements/         base.txt · dev.txt · prod.txt
│   └── manage.py
├── frontend/                 React 19 + TypeScript + Vite
│   └── src/
│       ├── api/              Axios client and React Query hooks
│       ├── components/       Shared UI components (+ __tests__)
│       ├── views/            Page-level screens (+ __tests__)
│       ├── i18n/             English / Urdu translations
│       ├── mocks/            MSW handlers and fixture data
│       ├── styles/           Design tokens
│       ├── test/             Vitest setup and accessibility suite
│       └── types/            Shared TypeScript types
├── docs/
│   └── api/openapi.yaml      API contract
└── AGENTS.md                 Architecture and engineering rules
```

Each backend app keeps the same shape: `models.py`, `serializers.py`, `admin.py`, `migrations/` and a `tests/` package.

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
python manage.py createsuperuser
python manage.py runserver        # http://localhost:8000
```

`manage.py` uses `config.settings.dev` by default. Production uses `config.settings.prod`, which needs the variables listed in `backend/.env.example` and the packages in `requirements/prod.txt`.

Run the automated check pipeline (connectors → normalizer → test engine):

```bash
python manage.py run_checks --tenant "Tenant name"
```

It runs these checks against every collected resource. A failed check creates a remediation task; a passed check stores a SHA-256 fingerprinted evidence record.

| Code | Check | PDPB clause |
|---|---|---|
| `T-SEC-STORAGE-ENCRYPT` | Cloud storage buckets encrypted at rest | s.9(2)(a) |
| `T-SEC-STORAGE-NO-PUBLIC` | Cloud storage public access blocked | s.9(2)(a) |
| `T-SEC-DB-ENCRYPT` | Database volumes encrypted | s.9(2)(a) |
| `T-ID-MFA-ENFORCED` | MFA enabled on every account | s.9(2)(c) |
| `T-ID-OFFBOARDING` | Accounts inactive for 90+ days removed | s.9(2)(c) |
| `T-DEV-DISK-ENCRYPT` | Laptop disk encryption on | s.9(2)(b) |
| `T-DEV-SCREEN-LOCK` | Laptop screen lock configured | s.9(2)(b) |
| `T-XB-01` | Critical personal data stored inside Pakistan | s.31(2) |

API endpoints available now (login required):

| Endpoint | Returns |
|---|---|
| `GET /api/status/` | Backend health check |
| `GET /api/categories/` | The compliance areas assessed |
| `/admin/` | Django admin for all models |

The planned API contract is in [docs/api/openapi.yaml](docs/api/openapi.yaml).

### Frontend

Requires Node.js 22+.

```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

## Testing

```bash
cd backend  && python manage.py test
cd frontend && npm test
```

## Known issues

- 4 tests in `frontend/src/views/__tests__/IntegrationsView.test.tsx` fail. They look for content the Integrations page doesn't render yet.
- `frontend/src/main.tsx` starts the MSW mock server every time the app loads, including production builds. It should start only in development or tests.
- Deleting a tenant also deletes its evidence through a database cascade, which bypasses the evidence immutability rule.

## Contributing

1. Read [AGENTS.md](AGENTS.md) first. Every change needs tests, no secrets in code, and permissions must be checked on the server.
2. Create a branch from `main`, for example `feat/dsr-clock` or `fix/msw-dev-only`.
3. Run the backend and frontend tests before you push.
4. Open a pull request into `main` and ask a teammate to review it.

After pulling changes that add migrations, run `python manage.py migrate`. If migrations were regenerated, delete `backend/db.sqlite3` first.

## Team

| Name | Student ID |
|---|---|
| Abbas Alamgir | 2024004 |
| Ehtisham ul Hassan | 2024152 |
| Muhammad Danish | 2024372 |
| Ahmad Ali Khan | 2024063 |

Project report: [Overleaf](https://www.overleaf.com/1281338199shxvtdymbvtt#e55580)
