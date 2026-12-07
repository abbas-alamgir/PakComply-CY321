# AGENTS.md — PakComply Project Architecture & Engineering Guidelines

## 1. Project & System Overview

**PakComply** is an automated, continuous data protection compliance assessment and management platform for Pakistani organizations, modelled on modern automated compliance architectures (such as Vanta), specifically engineered for:
1. **Pakistan Personal Data Protection Bill (PDPB), 2023 (Draft)**
2. **PKCERT Mandatory Data Protection Measures for Organizations Handling PII (2025 Advisory)**

Unlike purely technical security-configuration scanners (e.g. SOC 2 checkers), PakComply addresses both technical security safeguards (PDPB s.9) and legal/privacy operational requirements (data inventories, ROPA, consent ledgers, notice registers, DSR management with statutory deadline clocks, breach notifications within 72 hours, and cross-border transfer controls).

---

## 2. Chosen Technology Stack

* **Backend**:
  * **Framework**: Python 3.14 + Django 6.1 + Django REST Framework (DRF) 3.18
  * **CORS & Middleware**: `django-cors-headers`
  * **Database (Now)**: SQLite (`db.sqlite3`) for local rapid development and zero-dependency testing.
  * **Database (Production Target)**: PostgreSQL with Row-Level Security (RLS) for hard tenant data isolation and per-tenant cryptographic keys.
  * **Task & Job Queue (Target)**: Celery + Redis for scheduled connector syncs and test evaluation runs.
  * **Object Storage (Target)**: S3-compatible immutable object store (WORM / write-once-read-many) with SHA-256 integrity hashing for the Evidence Vault.
* **Frontend**:
  * **Framework**: React 19 + TypeScript + Vite 8
  * **State & Querying**: TanStack React Query v5, Axios
  * **Forms & Validation**: React Hook Form, Zod
  * **UI & Styling**: CSS Modules with design tokens (`tokens.css`), Radix UI Primitives, Recharts
  * **Mocking**: Mock Service Worker (MSW v3) — used *only* for frontend unit/mock testing. Production and development API traffic proxies to the Django backend.
  * **Localization**: `react-i18next` with bilingual support: English (`en`) and Urdu (`ur`) featuring automated LTR/RTL layout switching.
  * **Accessibility (a11y)**: WCAG 2.2 AA compliant, validated using `axe-core`.

---

## 3. High-Level Architecture (9 Layers)

```
+-------------------------------- Customer Environment -------------------------------+
|  Cloud (AWS/GCP/Azure) | Identity (Google/Entra/Okta) | HR | Databases | Laptops | Customer Apps |
+-------------------------------------------+-----------------------------------------+
                                            | (Read-only APIs, agent, scanner)
+-------------------------------------------v-----------------------------------------+
| Layer 1: Connectors       | Read-only scheduled collectors, raw snapshot ingestion  |
+-------------------------------------------+-----------------------------------------+
| Layer 2: Normalizer       | Converts provider data to canonical Resource models     |
+-------------------------------------------+-----------------------------------------+
| Layer 3: Resource Store   | Current asset inventory + diff-based snapshot history   |
+-------------------------------------------+-----------------------------------------+
| Layer 4: Test Engine      | Config, data-model, clock, document, attestation checks  |
+-------------------------------------------+-----------------------------------------+
| Layer 5: Framework Engine | Applicability scoping, control status, roll-up scoring   |
+-------------------------------------------+-----------------------------------------+
| Layer 6: Privacy Ops      | ROPA, notices, consent ledger, DSR, breach, transfers   |
+-------------------------------------------+-----------------------------------------+
| Layer 7: Evidence Vault   | Write-once SHA-256 hashed evidence and document records |
+-------------------------------------------+-----------------------------------------+
| Layer 8: Clocks & Workflow| Statutory deadline countdowns (50%/80% alerts) & tasks   |
+-------------------------------------------+-----------------------------------------+
| Layer 9: Portals & API    | Tenant Dashboard, Read-Only Auditor Portal, Trust Center|
+-------------------------------------------------------------------------------------+
```

---

## 4. MVP Implementation Scope (Phases 0–2)

The minimum viable product delivery follows Phases 0 through 2 of the Architecture Plan:

### Phase 0: Foundation
* Multi-tenant data models (`Tenant`, `User`, `AuditLog`, `Framework`, `Requirement`, `Control`, `TestDefinition`, `TestResult`, `Task`).
* Tenancy isolation: Every tenant-owned record carries `tenant_id`; every query filters by `tenant_id`.
* Scoping engine: Onboarding flags (`role`, `significant_flag`, `handles_children`, `handles_sensitive`, `handles_critical`, `sends_data_abroad`, `uses_automated_decisions`, `processes_biometric_data`).
* Rulebook loader: Django management command loading Part 8 obligations into `Requirement` records with statutory clauses, applicability conditions, deadline specifications, and penalties.

### Phase 1: Security Safeguards (s.9)
* Canonical `Resource` and `ResourceSnapshot` schema.
* Read-only connector ingestion for Identity Provider (Google Workspace / Entra ID) and Cloud Provider.
* 15–20 technical configuration checks evaluated against canonical resources.
* Automated issue creation: Test failure automatically yields a `Task`.

### Phase 2: Privacy Operations Layer
* **ROPA (Record of Processing Activities)** (s.5, s.12).
* **Notice Register & Consent Ledger** (s.6, s.7).
* **Data Subject Request (DSR) Manager** (s.16–29) with statutory deadline clocks:
  * 30-day Access / Correction deadline (+14 days extension).
  * 14-day Erasure deadline.
  * 21-day Damage / Distress reply deadline.
* **Breach Manager** (s.13) with the statutory 72-hour countdown clock and Commission notification template.
* Alerts firing at 50% and 80% of allowed time, and upon breach of deadline.

---

## 5. Non-Negotiable Engineering Rules

1. **Every Change Needs Tests**:
   * No backend model, serializer, or view is merged without automated unit tests.
   * Every role permission must be explicitly asserted with positive and negative test cases.
   * Deadline clocks must be tested with frozen/mocked time across 0%, 50%, 80%, and 100%+ intervals.
   * Frontend components must pass Vitest, React Testing Library, and axe-core accessibility checks.
2. **No Secrets in Code**:
   * API keys, tokens, signing secrets, and database credentials must never be committed to source code.
   * Connectors use credential references to environment variables or a secrets vault.
   * Django `SECRET_KEY` and third-party secrets are loaded from `.env` or system environment.
3. **Roles Enforced Server-Side**:
   * Authorization must never rely on client-side state or UI hiding.
   * DRF permission classes (`IsAuthenticated`, `IsComplianceLead`, `IsAuditorReadOnly`, `IsITStaffViewer`) validate every single HTTP request.
   * **Auditor (`auditor` / `reviewer`)**: Read-only access across all compliance artifacts, tests, and evidence. Any `POST`, `PUT`, `PATCH`, or `DELETE` attempt by an Auditor must return HTTP `403 Forbidden`.
   * **Tenant Isolation**: Users can only query or mutate rows where `tenant_id == request.user.tenant_id`. Cross-tenant queries are blocked at the ORM / view queryset level.
4. **Evidence Immutability**:
   * Evidence records are write-once. Updates and deletions are forbidden.
   * Every evidence upload requires a calculated SHA-256 fingerprint, capture timestamp, and retention duration.
