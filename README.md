# PakComply

An automated data protection compliance assessment and management tool for organisations in Pakistan.

PakComply checks an organisation against:

1. **Pakistan Personal Data Protection Bill (PDPB), 2023 (Draft)**
2. **PKCERT Mandatory Data Protection Measures for Organisations Handling PII (2025 Advisory)**

It connects read-only to cloud, identity and device systems, runs automated security checks (PDPB s.9), tracks statutory deadlines, and keeps tamper-evident evidence for auditors. Architecture and engineering rules are in [AGENTS.md](AGENTS.md).

**Course:** CY321 Secure Software Design · **Project ID:** 32101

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

## Team

| Name | Student ID |
|---|---|
| Abbas Alamgir | 2024004 |
| Ehtisham ul Hassan | 2024152 |
| Muhammad Danish | 2024372 |
| Ahmad Ali Khan | 2024063 |

Project report: [Overleaf](https://www.overleaf.com/1281338199shxvtdymbvtt#e55580)
