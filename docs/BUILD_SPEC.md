# PakComply: Build Specification v2

An automated data protection compliance assessment and management tool for
Pakistan's Personal Data Protection Bill, 2023 (Project ID: 32101).

Version 2 of this specification replaces the original "Build Specification for
Claude Code". It keeps that document's product scope and rulebook. It is
adapted to the PakComply code that already exists (Django + React), and it
adds what a production release needs. Appendix A lists every change from v1
and the reason for it.

---

## How to use this file

This file lives at `docs/BUILD_SPEC.md` in the existing PakComply repository.
`AGENTS.md` holds the standing engineering rules and the frontend design
system. This file holds the product scope and the build plan. If the two ever
disagree, stop and ask the project owner which one is correct.

Instructions for Claude Code or any other developer:

1. Extend the existing codebase. Do not start a new repository, and do not
   replace the tech stack in Section 3 without the owner's approval.
2. Build the phases in Section 15 in order. Finish and test each phase before
   starting the next. After each phase, run the checks in its "Done when"
   line, fix the failures, then summarise what was built.
3. Do not invent legal rules. Use only the rulebook in Section 7. A rule is
   shown as "unverified" until a person has checked it against the Bill text
   (Section 7.1).
4. Where this spec says "Commission-defined", build a configurable
   placeholder that reports `pending_commission`. Never hard-code a guess.
5. Ask the owner before skipping a requirement or changing a decision written
   here.

---

## Part A: How Vanta works (the model PakComply follows)

Vanta does not publish its code. The behaviour below comes from its public
documentation, and PakComply uses it as a reference architecture. The product
itself must never use Vanta's name, logo or copy.

1. **Integrations (connectors).** Read-only API connections to the customer's
   tools: cloud provider, identity provider, HR system, code host and
   ticketing. They read metadata (settings, user lists, configuration), never
   the contents of private data. The identity provider supplies the employee
   list.
2. **Device agent.** A small program on employee computers (a modified
   osquery). It reads settings only: disk encryption, OS version, screen lock,
   installed security software and user accounts. It never reads files,
   passwords, messages or browsing history.
3. **Tests.** Automated checks run against the collected data on a schedule
   (Vanta says hourly). A failing test creates a task.
4. **Controls.** Tests and documents attach to controls. A control passes when
   every mapped test and document passes.
5. **Frameworks.** Controls map to frameworks (SOC 2, ISO 27001, GDPR and
   others). One piece of evidence counts for every framework it applies to.
6. **Policies.** Policy templates that staff read and accept. The acceptance
   is evidence.
7. **Evidence and auditor portal.** Evidence is stored with timestamps, and
   auditors review it read-only.
8. **Privacy module.** Data inventory, ROPA export and DPIAs, linked to a
   privacy framework.

The chain PakComply keeps:

```
Framework -> Requirement -> Control -> Test / Document -> Result -> Evidence
```

The layered pipeline PakComply keeps:

```
Connectors -> Normalizer -> Resource store -> Test engine
  -> Control/framework engine -> Evidence store -> Dashboard/Reports
```

---

## Part B: What PakComply adds

Vanta has no Pakistan framework, no questionnaire-based assessment, no privacy
policy analysis, no consent checking and no fine-based risk scoring for
Pakistan. PakComply adds:

| ID | Feature |
|---|---|
| P1 | The PDPB 2023 rulebook, stored as versioned data (Section 7). |
| P2 | Pakistan-specific scoping: controller or processor, children, sensitive data, critical data, cross-border transfers, profiling. |
| P3 | A questionnaire-based assessment for organisations with no integrations, such as most Pakistani SMEs. |
| P4 | A Privacy Policy Analyzer that checks the 9 notice items of s.7(1), the notice language (s.7(3)), and third parties against the vendor register (s.8). |
| P5 | A Website Scanner: HTTPS, policy page, consent banner, trackers loaded before consent, child-directed tracking. |
| P6 | Consent checks: legal basis, proof of consent, explicit consent for sensitive and critical data, parental consent for children. |
| P7 | A critical-data location check: critical data must be on servers in Pakistan (s.31(2)). |
| P8 | Fine-based risk scoring using the Bill's penalty tiers. |
| P9 | "Claimed vs actual" mismatch detection: a questionnaire answer is compared with connector and agent results. |
| P10 | Pakistan-specific recommendations that cite sections of the Bill. |
| P11 | A PDPB readiness report (PDF) with a "draft Bill, not legal advice" disclaimer. |
| P12 | The status `pending_commission` for rules the Commission has not yet defined. It is never shown as a fail. |
| P13 | Breach manager and data subject request (DSR) tracker with statutory deadline clocks (s.13, s.16–29). |

---

## 1. Product summary

PakComply lets an organisation:

1. Answer onboarding questions and see which PDPB rules apply.
2. Fill in a compliance questionnaire and upload evidence.
3. Register its data inventory (ROPA), vendors and cross-border transfers.
4. Upload or link its privacy policy and get an automatic analysis.
5. Scan its website.
6. Connect Google Workspace or Microsoft 365, and AWS (all optional).
7. Install the PakComply agent on staff computers (optional; Windows first,
   then macOS and Linux).
8. See its gaps ranked by risk, with recommendations.
9. Track remediation as a checklist, with evidence.
10. Record personal data breaches and data subject requests, with deadline
    clocks and alerts.
11. Download a PDF readiness report.
12. Get alerts when a passing check starts failing (continuous monitoring).
13. Give an external auditor time-limited read-only access, and optionally
    publish a public trust page.

### Users and roles

These are the roles that already exist in `apps/tenancy/models.py`. Keep them.

| Role | Who | Access |
|---|---|---|
| `admin` | Compliance lead | Full access within their organisation, including users and settings. |
| `dpo` | Data protection officer | Full access to compliance data; approves documents, risk acceptance and breach notifications. |
| `engineer` | IT staff | Reads everything; manages integrations, devices and the agent; owns technical tasks. |
| `employee` | Staff member | Reads and accepts policies; sees and updates only tasks assigned to them. |
| `auditor` | External auditor | Read-only everywhere they have been granted access, for a limited time. Every write returns HTTP 403. |

The frontend must use these exact role names. The current `'reviewer'` checks
in the frontend are a bug (Section 18).

---

## 2. Non-negotiable rules

1. **The Bill is a draft.** Every report and dashboard shows this text:
   "Readiness assessment against the draft Personal Data Protection Bill,
   2023. Not legal advice. Not proof of legal compliance."
2. **Metadata only.** Connectors, the website scanner and the agent never
   read the values of customers' personal data, file contents, passwords,
   emails or browsing history.
3. **Minimal personal data held by PakComply itself.** PakComply stores only
   what it needs: user and staff names and email addresses, device hostnames,
   and the people who own tasks. DSR and breach records hold a reference
   number, not the requester's identity. PakComply does not host a consent
   ledger of its customers' data subjects; it checks that the customer keeps
   proof of consent (R-6.3). PakComply's own ROPA is in
   `docs/pakcomply_privacy.md` (Section 13.9).
4. **Credentials.** Every connector credential is read-only. It is encrypted
   with Fernet using a key from the environment. It is never stored in plain
   text, never returned by the API and never logged.
5. **Tenant isolation.** Every table an organisation owns carries `tenant_id`,
   and every query filters by it. This is enforced twice: by the
   `TenantManager` / tenant-scoped querysets in Django, and by PostgreSQL
   row-level security in production.
6. **Rules are data, not code.** Changing a rule's text, condition, penalty or
   mapping must not need a code change. Only a new kind of check needs code.
7. **Commission-defined items** show the status `pending_commission`.
8. **Append-only audit log** of every user action, login and download.
9. **Evidence is write-once.** It cannot be updated or deleted. Every piece of
   evidence has a SHA-256 hash, a capture time and a retention date.
10. **Roles are enforced on the server.** Hiding a button in the UI is not
    access control.
11. **No secrets in code.** Keys and passwords come from `.env` or the
    environment, never from the repository.
12. **Never use Python `eval()` or `exec()`** on rule conditions or on any
    other data.

---

## 3. Tech stack

The stack is the one the repository already uses. Do not change it without
the owner's approval.

### 3.1 Backend

| Area | Choice |
|---|---|
| Language and framework | Python 3.14, Django 6.1, Django REST Framework 3.18 |
| Database | SQLite for local development and fast tests; PostgreSQL 16 or newer for staging, production and the row-level security tests |
| Database driver | `psycopg` 3 |
| Migrations | Django migrations |
| Validation and API schema | DRF serializers; OpenAPI schema generated with `drf-spectacular` |
| Background jobs | Celery + Redis; `django-celery-beat` for schedules stored in the database. In development without Redis, Celery runs tasks inline (`CELERY_TASK_ALWAYS_EAGER`). |
| File storage | Local `MEDIA_ROOT` in development; S3-compatible storage (MinIO in Docker, or any S3 service) through `django-storages` + `boto3`, with object lock (WORM) where available |
| Browser authentication | Django session cookies + CSRF protection, `Argon2PasswordHasher` (`argon2-cffi`), TOTP MFA with `pyotp` |
| Agent authentication | Per-device bearer token; only its hash is stored |
| Encryption | `cryptography` (Fernet / MultiFernet for key rotation) |
| PDF reports | WeasyPrint (HTML template to PDF). On Windows it needs the Pango/GTK runtime; the Docker image includes it. |
| Policy analysis (optional AI) | Anthropic API through the `anthropic` SDK; model name from `LLM_MODEL`; a keyword analyzer that works offline is always available |
| Text extraction | `pypdf`, `python-docx`, `beautifulsoup4`, `langdetect` |
| Website scanning | `httpx`, `beautifulsoup4`; `playwright` (optional) for tracker detection |
| Connectors | `google-api-python-client` + `google-auth`; Microsoft Graph over `httpx` with `msal`; `boto3` |
| Rule data | `PyYAML` |
| File type checks | `filetype` (pure Python, works on Windows) |
| Logging and monitoring | JSON logs (`python-json-logger`) with a request ID; `sentry-sdk` (optional) |
| Security headers | Django 6 built-in Content Security Policy support, plus HSTS, secure cookies and `django-cors-headers` |

### 3.2 Frontend

| Area | Choice |
|---|---|
| Framework | React 19 + TypeScript + Vite 8 |
| Routing | `react-router-dom` 7 |
| Data and state | TanStack React Query v5, Axios |
| Forms | React Hook Form + Zod |
| UI | CSS Modules with the design tokens and primitives in `AGENTS.md` Section 6; Radix UI primitives; Recharts for charts |
| Languages | `react-i18next`; English and Urdu, with automatic right-to-left layout |
| Accessibility | WCAG 2.2 AA, checked with `axe-core` |
| Mocking | MSW, for tests only. In development, Vite proxies `/api` to Django. |

### 3.3 Agent

Python, packaged with PyInstaller into a single executable for each operating
system. The Windows checks use PowerShell; macOS and Linux use built-in
command-line tools (Section 8.9).

### 3.4 Tooling and operations

| Area | Choice |
|---|---|
| Backend tests | `pytest`, `pytest-django`, `factory_boy`, `time-machine` (frozen time), `moto` (AWS mocks), `respx` (httpx mocks), `coverage` |
| Frontend tests | Vitest, React Testing Library, axe-core; Playwright for end-to-end tests |
| Code quality | `ruff`, `mypy` with `django-stubs`, ESLint, the TypeScript compiler |
| Security scanning | `bandit`, `pip-audit`, `npm audit`, secret scanning (`gitleaks`) |
| Containers | Docker Compose with services api, worker, beat, postgres, redis, minio and frontend (development), plus nginx (production) |
| Web server | gunicorn behind nginx |
| CI | GitHub Actions: lint, type-check, test, security scan and build on every push and pull request |

### 3.5 Configuration (`.env.example`)

```
DJANGO_SETTINGS_MODULE, DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS,
DATABASE_URL, REDIS_URL,
FERNET_KEYS            (comma-separated; first key encrypts, all keys decrypt)
STORAGE_BACKEND, S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY,
EVIDENCE_RETENTION_DAYS (default 1095)
LLM_PROVIDER           (none | anthropic), ANTHROPIC_API_KEY, LLM_MODEL
AGENT_ENROLL_SECRET
EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, DEFAULT_FROM_EMAIL
SENTRY_DSN             (optional)
CORS_ALLOWED_ORIGINS, CSRF_TRUSTED_ORIGINS
```

---

## 4. System architecture

### 4.1 Layers

These are the nine layers from `AGENTS.md`, with the inputs this spec adds.

```
+------------------------------- Organisation --------------------------------+
| Staff PCs (agent) | Website | Google / Microsoft | AWS | Documents | People  |
+---------+---------+----+----+---------+----------+--+--+-----+-----+---------+
          |              |              |             |        |
          v              v              v             v        v
+-----------------------------------------------------------------------------+
| 1 CONNECTORS AND INPUTS                                                      |
|   Onboarding | Questionnaire | Data inventory | Vendor register             |
|   Policy analyzer | Website scanner | Identity | Cloud | Agent API          |
+-----------------------------------------------------------------------------+
| 2 NORMALIZER        -> canonical Resource rows                               |
| 3 RESOURCE STORE    -> current state + snapshot history (only on change)     |
| 4 TEST ENGINE       -> config, data, clock, document, questionnaire,         |
|                        attestation, policy and website tests                 |
| 5 FRAMEWORK ENGINE  -> applicability, requirement status, mismatches,        |
|                        risk scores, findings, recommendations                |
| 6 PRIVACY OPS       -> ROPA, vendors, transfers, notices, DSR, breaches      |
| 7 EVIDENCE VAULT    -> write-once, SHA-256 hashed evidence and documents     |
| 8 CLOCKS & WORKFLOW -> statutory deadlines, tasks, exceptions, alerts        |
| 9 PORTALS & API     -> dashboard, reports, auditor portal, trust page        |
+-----------------------------------------------------------------------------+
  Cross-cutting: authentication and roles | tenancy + row-level security |
  scheduler (Celery beat) | audit log | settings | logging and monitoring
```

### 4.2 One run cycle

Connector runs and scans are scheduled daily by default. Each tenant can
change the schedule and can press "Run now".

1. The scheduler starts each enabled connector or scan as a Celery task.
2. The connector stores a raw snapshot (JSON) of what it read.
3. The normalizer updates `Resource` rows and writes a `ResourceSnapshot`
   only if the state hash changed.
4. The test engine evaluates every applicable test.
5. A `TestResult` is written. If a status moves from pass to fail, a `Task`
   and an `Alert` are created.
6. Control and requirement statuses are recomputed (Section 9.2).
7. Evidence is captured automatically: the result JSON plus its SHA-256 hash.
8. Mismatches, findings, risk scores and recommendations are recomputed for
   the current assessment.
9. A failed run sets the integration's status to `error`, records the error
   with secrets removed, raises an alert, and retries with exponential
   backoff (3 attempts).

---

## 5. Repository structure

```
PakComply-CY321/
  AGENTS.md                  engineering rules + frontend design system
  README.md                  setup, demo and operations guide
  CHANGELOG.md
  .env.example
  .github/workflows/ci.yml
  docker-compose.yml         development stack
  deploy/
    docker-compose.prod.yml
    Dockerfile.api, Dockerfile.frontend
    nginx/pakcomply.conf
    backup/                  pg_dump and restore scripts
  backend/
    manage.py
    requirements/            base.txt, dev.txt, prod.txt (pinned versions)
    config/
      settings/              base.py, dev.py, test.py, prod.py
      urls.py, celery.py, asgi.py, wsgi.py
    apps/
      core/                  TenantManager, permissions, crypto, audit helpers,
                             condition evaluator, pagination, error format,
                             health checks, request-ID middleware
      tenancy/               Tenant, User, AuditLog, login, MFA, invites,
                             scoping endpoints
      compliance/            Framework, Requirement, Control, TestDefinition,
                             TestResult, Task, TestException, seed loader,
                             test registry and test functions, rule engine
        engine/
          registry.py
          rule_engine.py
          checks/            config_tests.py, data_tests.py,
                             document_tests.py, questionnaire_tests.py,
                             clock_tests.py, policy_tests.py,
                             website_tests.py, device_tests.py
      assessments/           Assessment, Question, Answer, Finding, Mismatch,
                             Recommendation, risk.py, mismatch.py,
                             recommendations.py
      inventory/             Resource, ResourceSnapshot, Person, Device,
                             DataStore, DataCategory, ProcessingActivity,
                             normalizer.py, region map, ROPA import/export
      vendors/               Vendor, CrossBorderTransfer
      policies/              PolicyDocument, PolicyAnalysis, analyzer/
                             (analyzer.py, keyword_rules.py, llm.py, schema.py)
      website/               WebsiteScan, scanner.py, trackers.py,
                             cmp_signatures.py
      integrations/          Integration, connectors/ (base.py,
                             google_workspace.py, microsoft365.py, aws.py,
                             registry.py)
      agent/                 enrolment codes, device tokens, report endpoint
      privacy_ops/           DataSubjectRequest, Breach, clocks.py
      evidence/              Evidence, Document, PolicyAcceptance
      reports/               Report, PDF builder, templates/report/
      alerts/                Alert, notification sending (in-app and email)
      portal/                AuditorGrant, TrustPage
      dashboard/             aggregate endpoint
    seed/
      rulebook_pdpb_2023.yaml
      controls.yaml
      tests.yaml
      questionnaire.yaml
      recommendations.yaml
      data_categories.yaml
      region_country_map.yaml
    tests/                   cross-app integration and security tests
  frontend/
    src/
      views/                 one folder or file per page (Section 10.5)
      components/, api/, hooks/, i18n/, styles/, types/
      mocks/                 MSW handlers, used by tests only
      test/
    e2e/                     Playwright tests
  agent/
    pakcomply_agent.py
    checks_windows.py, checks_macos.py, checks_linux.py
    config.example.json
    build_exe.md
  docs/
    BUILD_SPEC.md            this file
    architecture.md          layers, run cycle, risk formula
    rulebook.md              how rules are written, verified and versioned
    api/openapi.yaml         generated from drf-spectacular
    agent_privacy.md         what the agent collects, shown at install
    threat_model.md          STRIDE threat model and abuse cases
    security_requirements.md OWASP ASVS Level 2 mapping
    pakcomply_privacy.md     PakComply's own ROPA and privacy notice
    runbooks/                deploy, backup and restore, incident response,
                             key rotation
    legal/                   the Bill text used to verify the rulebook
  scripts/                   helper scripts (the demo seed is a management
                             command: `python manage.py seed_demo`)
```

---

## 6. Data models

Every model an organisation owns has `id` (UUID), `tenant` (foreign key,
indexed), `created_at` and `updated_at`, and uses `TenantManager`. In the
lists below, `[a|b]` means a choice field. "Existing" means the model is
already in the code and must be extended with migrations, not replaced.

### 6.1 Tenancy and users

- **Tenant** (existing; shown in the UI as "Organisation"): `name`, `sector`,
  `size` [`1-10`|`11-50`|`51-250`|`251-1000`|`1000+`],
  `approx_data_subjects` [`<1k`|`1k-10k`|`10k-100k`|`>100k`],
  `role` [`controller`|`processor`|`both`], `significant_flag`,
  `handles_children`, `handles_sensitive`, `handles_critical`,
  `sends_data_abroad`, `uses_automated_decisions`,
  `processes_biometric_data`, `in_scope` (false for purely household use),
  `hosting_region`, `hosting_notes`, `settings_json` (thresholds such as the
  maximum admin count, the patch window and the evidence retention period).
- **User** (existing): `email` (unique, used to log in), `name`,
  `role` [`admin`|`dpo`|`engineer`|`employee`|`auditor`], `mfa_secret_enc`,
  `mfa_enabled`, `mfa_recovery_codes_hash`, `status`
  [`active`|`inactive`|`suspended`], `failed_login_count`, `locked_until`,
  `last_login`, `password_changed_at`.
- **Invite**: `email`, `role`, `token_hash`, `expires_at`, `accepted_at`,
  `invited_by`.
- **AuditLog** (existing): `actor`, `action`, `object_type`, `object_id`,
  `at`, `ip`, `user_agent`, `request_id`, `details`. Insert only. Updates
  and deletes are refused in code and, on PostgreSQL, by a trigger.

### 6.2 Framework, rules, controls, tests

The framework, requirement and test definitions are global (`tenant` is
null). A tenant may add its own controls.

- **Framework** (existing): `code` (`PDPB-2023`), `name`, `version`,
  `status` [`draft`|`enacted`|`advisory`], `source_url`, `effective_date`
  (null while the Bill is a draft).
- **Requirement** (existing; extend it): `id` = `rule_id` (for example
  `R-7.1`), `framework`, `ref` (for example `s.7(1)`), `section`, `title`,
  `plain_text` (rename the current `summary` field), `applies_to`
  [`controller`|`processor`|`both`], `condition_expr`, `check_types` (list),
  `deadline_spec`, `penalty_tier` [`T1`..`T5`], `penalty_amount_usd`,
  `commission_defined`, `area`, `verified` (bool), `verified_by`,
  `verified_at`, `legal_review_note`.
- **Control** (existing): `code`, `name`, `description`, `type`
  [`technical`|`process`|`document`|`attestation`], `owner`, `status`,
  `requirements` (many-to-many).
- **TestDefinition** (existing; extend it): `code`, `name`, `kind`
  [`config`|`data`|`clock`|`document`|`questionnaire`|`attestation`|
  `policy`|`website`|`device`], `target_type`, `logic_ref`, `schedule`,
  `severity` [`low`|`medium`|`high`|`critical`], `freshness_hours` (how long
  a result stays current), `remediation_text`, `version`, `controls`
  (many-to-many).

### 6.3 Assessment

- **Assessment**: `framework_version`, `started_at`, `completed_at`,
  `status` [`in_progress`|`completed`], `scope_snapshot_json`,
  `readiness_pct`, `weighted_score`, `created_by`. Completing an assessment
  freezes its results; a new one starts from a copy of the answers.

### 6.4 Questionnaire

- **Question** (global): `code`, `requirements` (many-to-many), `group`,
  `order`, `text_en`, `text_ur`, `help_text_en`, `help_text_ur`,
  `answer_type` [`yes_no_partial_na`|`text`|`number`|`choice`], `choices`,
  `evidence_required`, `auto_check_test_code` (nullable), `condition_expr`.
- **Answer**: `assessment`, `question`, `value`, `comment`, `evidence`
  (many-to-many), `answered_by`, `answered_at`.

### 6.5 Inventory, vendors, policies

- **DataStore** (existing; extend it): `name`, `kind`
  [`database`|`bucket`|`file_share`|`saas`|`paper`|`other`], `provider`,
  `region`, `country` (ISO code), `in_pakistan` (nullable: unknown is
  allowed), `encrypted_at_rest` (nullable), `resource` (nullable link to a
  connector resource), `location_attested_by`, `location_attested_at`.
- **DataCategory** (global seed list plus tenant additions): `name`,
  `data_class` [`ordinary`|`sensitive`|`critical`], `sensitive_type`
  (nullable), `concerns_children`.
- **ProcessingActivity**: `name`, `purpose`, `legal_basis`
  [`consent`|`contract`|`pre_contract`|`legal_obligation`|
  `medical_public_health`|`vital_interests`|`court_order`|
  `legitimate_interest`|`statutory_function`], `legal_basis_note`,
  `categories`, `data_stores`, `vendors` (all many-to-many),
  `subject_types`, `retention_period_days`, `retention_mechanism`,
  `cross_border`, `destination_countries`, `children_data`,
  `automated_decisions`, `explicit_consent_obtained`,
  `sensitive_condition` (nullable), `owner`.
- **Vendor**: `name`, `role` [`processor`|`third_party`|`recipient`],
  `country`, `handles_personal_data`, `contract_evidence`,
  `security_review_evidence`, `last_review_at`, `listed_in_notice`,
  `listed_in_notice_source` [`analyzer`|`manual`].
- **CrossBorderTransfer**: `activity`, `vendor`, `destination_country`,
  `data_class`, `basis` [`adequacy`|`explicit_consent`|
  `binding_contract`|`commission_permission`], `evidence`.
- **PolicyDocument**: `source` [`upload`|`url`|`paste`], `url`, `file_ref`,
  `text`, `text_hash`, `language`, `version`, `uploaded_at`, `uploaded_by`.
  Each version of the published notice is kept; this is the notice register.
- **PolicyAnalysis**: `policy_document`, `analyzer` [`llm`|`keyword`],
  `model_name`, `result_json`, `score`, `created_at`.

### 6.6 Integrations, resources, devices

- **Integration** (existing): `type` [`google_workspace`|`microsoft365`|
  `aws`], `status` [`connected`|`error`|`disabled`], `credential_enc`
  (replaces `credential_ref`), `scopes`, `config_json`, `schedule`,
  `last_run_at`, `last_error`.
- **Resource** and **ResourceSnapshot** (existing): unchanged, plus the
  types `user_account`, `bucket`, `database`, `device` and `website`.
- **Person** (existing): staff list from the identity provider or entered by
  hand.
- **Device** (existing; extend it): `hostname`, `os`, `os_version`,
  `agent_version`, `agent_token_hash`, `last_seen`, `state_json`,
  `owner_email` (nullable), `person` (nullable), `retired_at`.
- **AgentEnrollCode**: `code_hash`, `expires_at` (24 hours), `max_uses`,
  `uses`, `created_by`.
- **WebsiteScan**: `urls`, `status`, `started_at`, `finished_at`,
  `result_json`, `child_directed`.

### 6.7 Results, findings, recommendations, tasks

- **TestResult** (existing; extend it): `assessment` (nullable),
  `test`, `resource` (nullable), `status` [`pass`|`fail`|`partial`|
  `needs_evidence`|`not_applicable`|`pending_commission`|`snoozed`]
  (rename the current `needs_data` to `needs_evidence`), `evaluated_at`,
  `detail_json`, `snapshot`, `framework_version`, `source`
  [`automatic`|`questionnaire`|`attestation`].
- **Mismatch**: `assessment`, `requirement`, `question`, `claimed_value`,
  `observed_status`, `observed_summary`, `source_test_results`
  (many-to-many), `resolved_at`.
- **Finding**: `assessment`, `requirement`, `status`, `impact`,
  `likelihood`, `exposure`, `risk_score`, `risk_band`
  [`low`|`medium`|`high`|`critical`], `rationale`, `mismatch` (bool).
- **Recommendation**: `finding`, `text`, `bill_reference`, `priority`
  [`p1`|`p2`|`p3`], `effort` [`low`|`medium`|`high`],
  `suggested_due_days`.
- **Task** (existing; extend it): `source_type`, `source_id`, `title`,
  `description`, `assignee`, `due_at`, `status` [`open`|`in_progress`|
  `done`|`accepted_risk`] (rename the current `todo` to `open`), `priority`,
  `external_ticket_ref`.
- **TestException**: `test`, `resource` (nullable), `reason`,
  `requested_by`, `approved_by` (must be `admin` or `dpo`, and not the
  requester), `expires_at` (at most 12 months away). While it is active,
  the matching results count as `snoozed`.

### 6.8 Evidence, documents, reports, alerts

- **Evidence** (existing; extend it): `control`, `requirement`,
  `assessment` (all nullable), `source` [`auto`|`upload`], `test_result`
  (nullable), `file`, `file_name`, `file_size`, `mime_type`, `title`,
  `captured_at`, `hash` (SHA-256), `retention_until`, `uploaded_by`.
  Write-once.
- **Document**: `type` [`policy`|`notice`|`contract`|`training`|
  `procedure`|`report`], `title`, `version`, `status`
  [`draft`|`approved`|`retired`], `approved_by`, `approved_at`, `file`,
  `hash`, `requires_acceptance`.
- **PolicyAcceptance**: `document`, `user`, `accepted_at`. Insert only.
- **Report**: `assessment`, `kind` [`full`|`executive`], `file`, `hash`,
  `created_by`, `created_at`.
- **Alert**: `type`, `message`, `severity`, `related_type`, `related_id`,
  `recipient` (nullable means everyone with `admin` or `dpo`), `read_at`,
  `emailed_at`.

### 6.9 Privacy operations

- **DataSubjectRequest**: `reference` (an internal number; no requester
  identity), `type` [`access`|`correction`|`erasure`|`withdraw_consent`|
  `object`|`portability`|`automated_decision`|`grievance`], `received_at`,
  `due_at`, `extended_due_at`, `extension_reason`,
  `commission_notified_at`, `status` [`open`|`extended`|`completed`|
  `refused`], `outcome`, `refusal_reason`, `owner`.
- **Breach**: `reference`, `detected_at`, `aware_at`, `description`,
  `data_categories`, `approx_subjects`, `approx_records`, `consequences`,
  `measures`, `commission_notified_at`, `subjects_notified_at`,
  `delay_reason`, `status` [`open`|`notified`|`closed`], `owner`. The
  description must not contain personal data values; the form says so.

### 6.10 Portal

- **AuditorGrant**: `user` (role `auditor`), `scope` (assessment IDs or
  "all"), `starts_at`, `expires_at`, `granted_by`, `revoked_at`. An auditor
  with no active grant sees nothing.
- **TrustPage**: `enabled`, `slug`, `published_controls` (many-to-many),
  `contact_email`, `updated_at`. Public and read-only; it shows only the
  controls the tenant chooses, never evidence files.

---

## 7. Rulebook (`seed/rulebook_pdpb_2023.yaml`)

The loader (`python manage.py load_rulebook`) reads the YAML files and
upserts by `rule_id`, so running it twice changes nothing. A rule removed
from the YAML is marked inactive, never deleted, because old results point
to it.

Fields per rule: `rule_id`, `section`, `title`, `plain_text`, `applies_to`
(C = controller, P = processor, B = both), `condition`, `check_types`,
`penalty_tier`, `commission_defined`.

### 7.1 Verification and versioning

- The rule texts below paraphrase the draft Bill. Before release, a person
  checks each rule's section number, wording and penalty against the Bill
  text kept in `docs/legal/`, and sets `verified: true`, `verified_by` and
  `verified_at`. The UI shows an "Unverified" label on any rule that has not
  been checked.
- Each change to the rulebook bumps `Framework.version`. Every result
  records the version it was evaluated against.
- When the Bill is enacted, a new Framework version is added. Old
  assessments keep their version, and the two are never mixed.

### 7.2 Penalty tiers (used by risk scoring)

| Tier | Meaning | Section | Maximum fine |
|---|---|---|---|
| T5 | Critical data | s.48(3) | USD 1,000,000 |
| T4 | Sensitive data | s.48(2) | USD 500,000 |
| T3 | Unlawful processing | s.48(1) | USD 125,000 (repeat: 250,000) |
| T2 | Security | s.49 / s.23(4) / s.50(1) | USD 50,000 |
| T1 | No stated fine | none | none |

- Not responding to an enforcement notice: s.50(4), up to USD 2,000,000.
- Legal person: s.50(5), 1% of Pakistan gross revenue or USD 200,000,
  whichever is higher.

All amounts must be verified against the Bill text (Section 7.1).

### 7.3 Condition expressions

Conditions use the Tenant flag names from Section 6.1, for example:

```
handles_children
role in ['processor', 'both']
handles_sensitive or handles_critical
sends_data_abroad or handles_critical
uses_automated_decisions
significant_flag
```

They are evaluated by the safe evaluator in `apps/core/conditions.py`
(Section 8.1), never by `eval()`.

### 7.4 Rules

Encode at least these rules. The plain text paraphrases the Bill.

**Scope**

| Rule | Applies | Text | Checks |
|---|---|---|---|
| R-3.1 | B | Applies to controllers and processors established, present or registered in Pakistan. | scope |
| R-3.2 | B | Applies to foreign entities operating in, or profiling people in, Pakistan. | scope |
| R-3.3 | B | Applies to data collected from people inside Pakistan, including foreigners present there. | scope |
| R-34.1 | B | Purely personal or household processing is exempt. | scope |

**Lawful processing**

| Rule | Applies | Text | Checks | Tier / notes |
|---|---|---|---|---|
| R-5.1 | B | Process lawfully and fairly. | attestation | T3 |
| R-5.2 | B | Specified, explicit, legitimate purpose; data limited to the purpose. | data | T3 |
| R-5.3 | B | Register with the Commission, or intimate it if registered with another public body. | document | Commission-defined |
| R-5.4 | B | If classed "significant", appoint a qualified DPO. | data | condition `significant_flag`; Commission-defined |

**Consent and notice**

| Rule | Applies | Text | Checks | Tier / notes |
|---|---|---|---|---|
| R-6.1 | C | Obtain consent before processing unless another s.6(6) ground applies. | data, questionnaire | T3 |
| R-6.2 | C | Consent is free, specific, informed and unambiguous; no pre-ticked boxes. | questionnaire, website | T3 |
| R-6.3 | C | The controller must be able to prove consent. | questionnaire | T3 |
| R-6.4 | C | People can withdraw consent at any time. | questionnaire, website, policy | T1 |
| R-6.5 | C | After withdrawal, stop within a reasonable time and instruct processors to stop. | questionnaire | T2 (s.23(4)) |
| R-6.6 | C | Without consent, only the listed grounds: contract, pre-contract, legal obligation, treatment / public health / medical / research / emergency, vital interests, court order, legitimate interest (needs a written note), function under law. | data | T3 |
| R-7.1 | C | The notice must contain 9 items, (a)–(i): data collected and description; legal basis and retention period; source; cross-border transfers; rights and complaint contact; third parties; choices to restrict processing; obligatory or voluntary; consequence of refusing. | policy | T1 |
| R-7.2 | C | Notice is given at first request or collection, or before a new purpose or disclosure. | questionnaire | T1 |
| R-7.3 | C | Notice in English or an Article 251 language, with an easy language choice. | policy, website, questionnaire | T1 |
| R-8.1 | C | No disclosure without consent except for the original purpose, a directly related purpose, or third parties listed in the notice. | data (vendors vs notice) | T3 |
| R-24.1 | C | Other disclosures only on the listed grounds, and logged. | questionnaire | T3 |

**Security, retention, accuracy, records, breach**

| Rule | Applies | Text | Checks | Tier / notes |
|---|---|---|---|---|
| R-9.1 | B | Follow the Commission's security standards. | config | T2; Commission-defined |
| R-9.2a | B | Protect storage locations. | config (cloud), questionnaire | T2 |
| R-9.2b | B | Protect equipment. | config (agent), questionnaire | T2 |
| R-9.2c | B | Reliable, competent personnel: MFA, access reviews, offboarding, training. | config (identity), questionnaire | T2 |
| R-9.2d | B | Secure transfer: TLS, no plain HTTP. | config (website), questionnaire | T2 |
| R-9.3 | C | Ensure processors meet security standards (contract and review). | data (vendors) | T2 |
| R-9.4 | P | A processor is independently liable for security. | scope | T2 |
| R-10.1 | C | Keep data no longer than necessary. | data | T1 |
| R-10.2 | C | Destroy or delete data no longer needed. | data, questionnaire | T1 |
| R-11 | C | Keep data accurate and up to date. | questionnaire | T1 |
| R-12.1 | C | Keep records of processing, notices and requests. | data | T1 |
| R-12.2 | C | Keep the records in the Commission's format. | config | Commission-defined |
| R-12.3 | C | Regularly inform the Commission about data types and processing. | document | Commission-defined |
| R-13.1 | C | Breach: notify the Commission and data subjects within 72 hours where reasonably possible. | questionnaire, clock | T3 |
| R-13.2 | C | A late notice needs a valid reason. | questionnaire, clock | T1 |
| R-13.3 | C | Notice content: nature, categories and numbers; DPO contact; consequences; measures. | questionnaire, document | T1 |
| R-13.4 | C | Keep a record of all breaches. | questionnaire, data | T1 |
| R-13.5 | P | A processor notifies the controller and the Commission. | questionnaire | condition `role in ['processor', 'both']`; T1 |

**Children** (condition: `handles_children`)

| Rule | Applies | Text | Checks | Tier / notes |
|---|---|---|---|---|
| R-14.1 | B | Protect the child's rights and interests. | attestation | T3 |
| R-14.2 | B | Verify age and get parental or guardian consent before processing. | questionnaire, data | T3; verification method Commission-defined |
| R-14.4 | B | No processing likely to harm a child. | attestation | T3 |
| R-14.5 | B | No tracking, behavioural monitoring or targeted ads aimed at children. | website, questionnaire | T3 |

**Sensitive and critical data** (condition: `handles_sensitive or handles_critical`)

| Rule | Applies | Text | Checks | Tier / notes |
|---|---|---|---|---|
| R-15.1 | C | Sensitive or critical data only with explicit consent plus a listed condition (employment law, vital interests, medical, legal proceedings / advice / rights, justice, a function under written law), or data the person made public. | data | T4 / T5. The Bill's wording is ambiguous; flag for legal review. |

**Data subject rights**

| Rule | Applies | Text | Checks | Notes |
|---|---|---|---|---|
| R-16.1 | C | Give access and confirmation of processing. | questionnaire | |
| R-17.1 | C | Respond to an access request within 30 days. | questionnaire, clock | |
| R-17.2 | C | If unable, give written notice to the requester AND the Commission before day 30. | questionnaire, clock | |
| R-17.3 | C | Comply fully within 14 more days. | clock | |
| R-18 | C | Refuse access only on the listed grounds. | questionnaire | |
| R-19 | C | Allow correction requests. | questionnaire | |
| R-20.1 | C | Correct within 30 days and tell recipients of the last 12 months. | questionnaire, clock | |
| R-22 | C | A refusal to correct is notified within 30 days to the requester and the Commission. | questionnaire | |
| R-23.1 | C | Stop processing on written withdrawal. | questionnaire | T2 |
| R-25.1 | C | Stop processing that causes substantial unwarranted damage or distress, on notice; reply within 21 days. | questionnaire, clock | |
| R-26.1 | C | Erase on a valid request within 14 days. | questionnaire, clock | |
| R-26.2 | C | If the data was made public, tell processors to erase copies and links. | questionnaire | |
| R-27 | C | Support nomination after death or disability. | questionnaire | Commission-defined |
| R-28.1 | C | A written grievance channel, handled immediately. | questionnaire, website, policy | |
| R-29.1 | C | Data portability in a machine-readable format. | questionnaire | |
| R-29.4 | C | No solely automated decisions with legal or significant effect without explicit consent. | data | condition `uses_automated_decisions` |
| R-29.5 | C | Provide information on automated decisions and human review. | questionnaire | condition `uses_automated_decisions` |

**Transfers** (condition: `sends_data_abroad or handles_critical`)

| Rule | Applies | Text | Checks | Tier / notes |
|---|---|---|---|---|
| R-30 | B | No transfer to an unauthorised person or system. | data (vendors) | T3 |
| R-31.1 | C | Non-critical data abroad only with an adequate regime, plus explicit consent where applicable. | data | T3; adequacy list Commission-defined |
| R-31.2 | B | Critical data only on servers in Pakistan. | config (cloud), data (inventory) | T5 |
| R-32.1 | C | Without adequacy: a contract, explicit consent, an international obligation, or Commission permission. | document | T3 |

**Regulator**

| Rule | Applies | Text | Checks | Tier / notes |
|---|---|---|---|---|
| R-41 | B | Answer Commission information requests. | questionnaire | |
| R-50.2 | B | Answer an enforcement notice within 15 days. | questionnaire | |
| R-53 | B | Adopt security measures within 6 months of commencement. | clock (from `Framework.effective_date`; `pending_commission` while it is null) | T2 |
| R-40.2c | B | Prepare for the Commission's compliance framework (DPIA, data audits). | document | Commission-defined |

### 7.5 Known drafting problems in the Bill

Show these as notes on the Rulebook page:

- s.17(1) refers to s.31(2) (critical data location); this is probably an
  error.
- s.20(5) refers to s.17(1) for correction; it should be the correction rule.
- s.26(1)(c) refers to an objection under s.23(2), which has none.
- s.33 refers to s.8 for notice; notice is s.7.
- s.15(2) refers to clauses of "(b)" that are under "(a)".
- The contents page lists 58 sections; the text has 59.

---

## 8. Input modules

### 8.1 Onboarding and scoping

The onboarding questions set the Tenant flags:

- Are you established, registered or operating in Pakistan? Or are you
  foreign but serving or profiling people in Pakistan?
- Do you decide why and how data is used (controller), process it for
  others (processor), or both?
- Do you process data about people under 18?
- Do you process CNIC or passport numbers, health, biometric, genetic or
  financial data, religion, political views, caste or tribe, ethnicity, or
  criminal records? (sets `handles_sensitive`)
- Are you a public service provider, or do you hold data a regulator marks
  as critical? (sets `handles_critical`)
- Do you send personal data outside Pakistan, including to foreign cloud or
  SaaS services? (sets `sends_data_abroad`)
- Do you make automated decisions or profile people?
- How many people's data do you hold, roughly? (sets `approx_data_subjects`)
- Is the data used only for personal or household purposes? (sets
  `in_scope` to false, and the app explains that the Bill does not apply)

**Output:** the list of applicable rules, found by evaluating each rule's
`condition_expr` and `applies_to` against the flags. Changing a flag
re-runs the scoping and records the change in the audit log.

**Condition evaluator** (`apps/core/conditions.py`): a small, safe
expression language. It parses with Python's `ast` module, and it allows
only names from the Tenant flag allow-list, string and list literals,
`and`, `or`, `not`, `==`, `!=` and `in`. Anything else raises an error at
load time, so a bad rule fails the loader instead of failing open at run
time. It replaces the current `eval()` in `Requirement.is_applicable_to_tenant`.

### 8.2 Questionnaire (`seed/questionnaire.yaml`)

- 60–80 questions in these groups: Governance, Lawful basis and consent,
  Notice, Retention, Security, Vendors, Breach, Rights, Children, Sensitive
  and critical data, Transfers.
- Only questions whose condition matches the organisation are shown.
- Each answer becomes a `TestResult` through `questionnaire_tests`:

| Answer | Result |
|---|---|
| yes | `pass`, or `needs_evidence` if evidence is required and none is attached |
| partial | `partial` |
| no | `fail` |
| na | `not_applicable` (a comment is required) |

- A question may name an `auto_check_test_code`. The rule engine
  (Section 9.2) and the mismatch detector (Section 9.3) use it.
- Answers save as the user goes. The user can resume later, and each group
  shows its percentage complete.
- Questions and help text are in English and Urdu.

Example entries:

```yaml
- code: Q-SEC-01
  requirement_ids: [R-9.2c]
  text_en: "Is multi-factor authentication enforced for all staff accounts?"
  evidence_required: true
  auto_check_test_code: T-IDP-MFA-ALL
- code: Q-SEC-02
  requirement_ids: [R-9.2b]
  text_en: "Is full-disk encryption enabled on all computers that store personal data?"
  auto_check_test_code: T-DEV-DISK-ENC
- code: Q-BRE-01
  requirement_ids: [R-13.1, R-13.3]
  text_en: "Do you have an approved breach response procedure that notifies the Commission and affected people within 72 hours?"
  evidence_required: true
- code: Q-CON-03
  requirement_ids: [R-6.3]
  text_en: "Do you store proof of each consent (time, notice version, method)?"
```

### 8.3 Data inventory (ROPA)

- Create, read, update and delete for DataStore, DataCategory and
  ProcessingActivity.
- CSV import and export, with a downloadable template. Import validates
  every row and reports errors by row number before saving anything.
- A pre-seeded DataCategory list matching the sensitive types in s.2(kk)
  (`seed/data_categories.yaml`).
- ROPA export as CSV, and as a section of the PDF report.
- Resources found by connectors can be linked to DataStores, so the location
  check (T-XB-01) can run.

### 8.4 Vendor register and transfers

- Create, read, update and delete for Vendor and CrossBorderTransfer. The
  contract and the security review are uploaded as Evidence.
- `listed_in_notice` is filled in from the policy analysis's list of third
  parties (fuzzy name match, threshold 0.85). The user can override it, and
  the source is recorded.

### 8.5 Privacy Policy Analyzer (feature P4)

**Input:** a PDF or DOCX upload, a URL, or pasted text.

**Steps:**

1. Extract the text: `pypdf` for PDF, `python-docx` for DOCX, `httpx` +
   BeautifulSoup for a URL (navigation and footer removed).
2. Split it into paragraphs and sentences, keeping character offsets.
3. Detect the language (`langdetect`). Check that English or Urdu is
   present, and note any other language.
4. Classify the text against the 9 items of s.7(1):
   - a `data_collected`
   - b `legal_basis_and_retention`
   - c `data_source`
   - d `cross_border_transfers`
   - e `rights_and_contact`
   - f `third_parties`
   - g `restriction_choices`
   - h `obligatory_or_voluntary`
   - i `refusal_consequences`

   plus these extra checks: `withdrawal_of_consent` (s.6(4)),
   `grievance_channel` (s.28), `children` (s.14), `sensitive_data` mentions
   (s.15) and `retention_period_stated` (s.10).
5. Analyse in one of two modes:
   - **Mode A (AI), only if `LLM_PROVIDER` is set.** Send the text in chunks
     with a strict JSON schema. For each item the model returns
     `{status: present|missing|unclear, quotes: [at most 2 short quotes
     with character offsets], reason}`. Check that every quote actually
     appears in the text, and drop any that do not, so the analyzer cannot
     show made-up evidence. If the API fails, fall back to Mode B and say
     so in the result.
   - **Mode B (keywords), always available.** Keyword and regex patterns per
     item in `keyword_rules.py`, with weights; the status is set by
     thresholds. Patterns cover English and Urdu.
6. Extract the named third parties and countries, and compare them with the
   vendor register. Flag vendors that are not named (R-8.1) and transfers
   that are not disclosed (R-7.1(d)).
7. Store a `PolicyAnalysis` and create TestResults for R-7.1, R-7.3, R-6.4
   and R-28.1.

**Limits:** files up to 20 MB, text up to 200,000 characters. Fetching a URL
follows at most 3 redirects, refuses private and loopback IP addresses (to
prevent server-side request forgery), and times out after 15 seconds.

**UI:** the 9 items, each marked green, amber or red; quotes highlighted in
the policy text; score = items present / 9.

**Fixtures:** 3 sample policies in the tests: one complete, one missing
items (d) and (f), and one in Urdu and English.

### 8.6 Website scanner (feature P5)

**Input:** one or more URLs belonging to the organisation. The same
server-side request forgery protections as Section 8.5 apply.

**Checks:**

| Check | Rule |
|---|---|
| HTTP redirects to HTTPS; the certificate is valid; an HSTS header is present | R-9.2d |
| A privacy policy link is found (link text or URL contains "privacy", "privacy policy" or "رازداری"); if found, it is sent to the analyzer | R-7.1 |
| A consent banner is present: known consent-management scripts (`cmp_signatures.py`) or banner keywords | R-6.2 |
| Trackers load before any user interaction: Playwright loads the page and records network requests for 5 seconds without clicking; requests are matched against the domain list in `trackers.py` (analytics, ad networks, social pixels) | R-6.1, R-6.2; R-14.5 if the organisation marks the site as child-directed |
| Forms have pre-ticked consent checkboxes (`input[type=checkbox][checked]` near the words consent, agree or marketing) | R-6.2 |
| A contact or grievance link is present | R-28.1 |

The scanner respects `robots.txt` and only fetches the given pages and the
policy page. Without Playwright, the tracker check is skipped and marked
`needs_evidence`.

### 8.7 Identity connectors

**Google Workspace:** the Admin SDK Directory API, `users.list`, with the
read-only scope `admin.directory.user.readonly`. It connects through a
service account with domain-wide delegation, or through OAuth by an admin.
Fields used: `primaryEmail`, `isAdmin`, `suspended`, `isEnrolledIn2Sv`,
`isEnforcedIn2Sv`, `lastLoginTime`, `creationTime`.

**Microsoft 365:** Microsoft Graph,
`reports/authenticationMethods/userRegistrationDetails` (`isMfaRegistered`,
`isAdmin`) and `/users` (`accountEnabled`, `signInActivity`).

Check the exact scopes and field names in the official documentation before
writing the code.

**Tests:**

| Test | Checks | Rule |
|---|---|---|
| T-IDP-MFA-ALL | All active users have 2-step verification / MFA | R-9.2c |
| T-IDP-ADMIN-MFA | All admins have MFA (severity critical) | R-9.2c |
| T-IDP-INACTIVE-90 | Active accounts with no login in 90 days (an offboarding signal) | R-9.2c |
| T-IDP-ADMIN-COUNT | Number of admins is at or below the configured maximum | R-9.2c |

### 8.8 Cloud connector (AWS)

**Credentials:** an IAM role (preferred, using an external ID) or an IAM
user with the AWS managed policy `SecurityAudit`, which is read-only. Use
`boto3`.

**Calls:** `s3.list_buckets`, `get_bucket_location`,
`get_bucket_encryption`, `get_public_access_block`,
`get_bucket_policy_status`; `rds.describe_db_instances` (`StorageEncrypted`,
`PubliclyAccessible`) in each enabled region.

`region_country_map.yaml` maps each provider region to a country, and
`in_pakistan` is true when the country is `PK`. For on-premises stores, the
user attests the location.

**Tests:**

| Test | Checks | Rule |
|---|---|---|
| T-CLD-S3-ENC | Bucket encryption is enabled | R-9.2a |
| T-CLD-S3-PUBLIC | No bucket is public (severity critical) | R-9.2a |
| T-CLD-RDS-ENC | RDS storage is encrypted | R-9.2a |
| T-CLD-RDS-PUBLIC | RDS is not publicly accessible | R-9.2a |
| T-XB-01 | Every DataStore linked to a critical category is in Pakistan; an unknown region gives `needs_evidence`. Covers every DataStore kind, not only databases. | R-31.2 (critical) |

### 8.9 Agent (Windows, macOS, Linux)

**Purpose:** equipment security under s.9(2)(b). Read-only. Settings only.

**Enrolment:** an admin generates an enrolment code in the UI (valid for
24 hours, limited uses). The agent exchanges it for a per-device token. The
server stores only the token's hash. A device can be retired, which revokes
its token.

**Schedule:** every 6 hours (Windows Task Scheduler, macOS launchd, Linux
systemd timer, each created by the installer) and on demand. The agent sends
JSON over HTTPS to `/api/v1/agent/report`.

**Windows checks** (PowerShell through `subprocess`, output parsed as JSON):

| Check | Command or source |
|---|---|
| `disk_encryption` | `Get-BitLockerVolume -MountPoint C: \| Select ProtectionStatus,VolumeStatus`. Windows Home editions have no BitLocker: there the agent reads Device Encryption status, and if neither is available it reports `unsupported`, which gives `needs_evidence`, not `fail`. |
| `os` | `Get-CimInstance Win32_OperatingSystem \| Select Caption,Version,BuildNumber` |
| `last_patch_date` | Windows Update history through the `Microsoft.Update.Session` COM object; `Get-HotFix` is only a fallback because it misses some updates |
| `firewall` | `Get-NetFirewallProfile \| Select Name,Enabled` |
| `antivirus` | `Get-MpComputerStatus \| Select AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureLastUpdated` |
| `screen_lock` | Registry: `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System` `InactivityTimeoutSecs`, and `HKCU\Control Panel\Desktop` `ScreenSaveIsSecure`, `ScreenSaveTimeOut` |
| `local_admins` | `Get-LocalGroupMember -Group Administrators \| Select Name` |

**macOS checks:** `fdesetup status` (FileVault), `sw_vers`,
`softwareupdate --history`, `socketfilterfw --getglobalstate`, screen-lock
settings, and membership of the `admin` group.

**Linux checks:** `lsblk` + `cryptsetup` (LUKS), `/etc/os-release`, the
package manager's last update time, `ufw` or `firewalld` status, and
membership of the `sudo` / `wheel` group.

Some commands need admin rights. If one fails, the agent sends
`{"status": "unknown", "error": "..."}` for that check and never crashes.

**Privacy statement:** `docs/agent_privacy.md`, also shown during
installation, lists exactly what is collected and states that no files,
passwords or browsing data are read.

**Packaging:** one PyInstaller executable for each operating system,
documented in `agent/build_exe.md`. Release builds are code-signed
(Authenticode on Windows, a Developer ID on macOS). This needs a signing
certificate that the owner provides.

**Tests:**

| Test | Checks | Rule |
|---|---|---|
| T-DEV-DISK-ENC | Disk encryption is on | R-9.2b |
| T-DEV-FIREWALL | All firewall profiles are enabled | R-9.2b |
| T-DEV-AV | Antivirus and real-time protection are on; signatures are under 7 days old | R-9.2b |
| T-DEV-PATCH-30 | Last patch within 30 days (configurable) | R-9.2b |
| T-DEV-SCREENLOCK | Lock timeout is at most 900 seconds | R-9.2b |
| T-DEV-STALE | The device reported within 7 days; otherwise `needs_evidence` | R-9.2b |

---

## 9. Processing engine

### 9.1 Test registry

Each test is a Python function registered by its code:

```python
@register("T-CLD-S3-ENC")
def check(ctx: TestContext, resource: Resource | None) -> Result:
    ...
    return Result(status="pass", detail={...})
```

`ctx` gives the tenant, the current assessment, the settings and
tenant-scoped data access. A test function never runs a query that is not
tenant-scoped.

**Data tests:**

| Test | Checks | Rule |
|---|---|---|
| T-INV-PURPOSE | Every ProcessingActivity has a purpose and categories | R-5.2 |
| T-INV-LEGALBASIS | Every activity has a legal basis; `legitimate_interest` needs a note | R-6.6 |
| T-INV-RETENTION | Every activity has `retention_period_days` and a mechanism | R-10.1, R-10.2 |
| T-INV-SENSITIVE | Activities that use sensitive or critical categories have `explicit_consent_obtained` AND a `sensitive_condition` | R-15.1 |
| T-INV-CHILD | For child-data activities, the questionnaire confirms an age check and parental consent | R-14.2 |
| T-INV-PROFILING | Activities with automated decisions have explicit consent | R-29.4 |
| T-VEN-CONTRACT | Processors have contract evidence | R-9.3 |
| T-VEN-REVIEW | Processors were reviewed within 12 months | R-9.3 |
| T-VEN-NOTICE | All recipients are listed in the notice | R-8.1 |
| T-XB-BASIS | Every cross-border transfer has a basis and evidence | R-31.1, R-32.1 |
| T-DOC-BREACH | An approved breach procedure document exists | R-13.x |

**Clock tests** (from Section 11):

| Test | Checks | Rule |
|---|---|---|
| T-CLK-BREACH-72 | Every breach notified within 72 hours of `aware_at`, or a delay reason recorded | R-13.1, R-13.2 |
| T-CLK-DSR-ACCESS | Access requests answered within 30 days, or extended correctly | R-17.1–R-17.3 |
| T-CLK-DSR-CORRECT | Correction requests answered within 30 days | R-20.1 |
| T-CLK-DSR-ERASE | Erasure requests completed within 14 days | R-26.1 |
| T-CLK-DSR-DISTRESS | Damage or distress notices answered within 21 days | R-25.1 |
| T-CLK-COMMENCE | Security measures adopted within 6 months of commencement | R-53 |

A test for a Commission-defined rule returns `pending_commission`.

### 9.2 Rule engine

This section replaces v1's Section 9.2, whose steps 3 and 4 contradicted
each other.

For one assessment:

1. **Applicable requirements.** Evaluate each requirement's `applies_to` and
   `condition_expr` against the tenant flags.
2. **Gather results.** For each requirement, collect the latest result of
   every mapped test. Ignore `not_applicable` results and results covered by
   an active TestException (`snoozed`).
3. **Effective result for each question that has an automatic check.** If
   the automatic test has a current result (newer than its
   `freshness_hours`), that result is used and the answer is not. The answer
   is only compared with it (step 5). If there is no current automatic
   result, the answer is used.
4. **Requirement status** is the worst of the effective results, in this
   order: `fail` > `partial` > `needs_evidence` > `pass`.
   - It is `pending_commission` only if every result is pending.
   - It is `needs_evidence` if there are no results at all. An unanswered
     requirement never counts as passing.
5. **Claimed vs observed.** Rank the results as pass > partial > fail. If
   the answer claims a better result than the automatic check observed,
   create a Mismatch (Section 9.3). If the answer is worse than the
   observation ("no" while the check passes), the check's result stands and
   the finding gets a note asking the user to confirm the answer.
6. **Controls.** A control's status is the worst status of its mapped tests
   and documents, using the same order.

### 9.3 Mismatch detector (feature P9)

A Mismatch is created when a question's answer claims a better result than
its `auto_check_test_code` currently observes: "yes" against `partial` or
`fail`, or "partial" against `fail`. The Finding is marked `mismatch = true`,
which forces likelihood to 3 (Section 9.4). Example message:

> "You answered that MFA is enforced for all staff, but the Google Workspace
> check found 12 of 40 active users without 2-step verification."

A Mismatch is resolved automatically when the answer changes or when the
check starts to pass.

### 9.4 Risk scoring (feature P8)

- **Impact (1–5)** comes from the penalty tier: T5 = 5, T4 = 4, T3 = 3,
  T2 = 2, T1 = 1. If the requirement involves a data class the organisation
  holds, raise it to the highest relevant tier. For example, R-9.2a with
  critical data becomes 5.
- **Likelihood (1–3):** `fail` = 3; `partial` = 2; `needs_evidence` = 2;
  a pass whose newest evidence is over 12 months old = 1. A mismatch forces
  3.
- **Exposure (1.0–1.5):** +0.2 for public exposure (a public bucket, a
  website issue); +0.2 for children's data; +0.1 for large scale (more than
  250 staff, or more than 10,000 data subjects). Capped at 1.5.
- `risk_score = round(impact * likelihood * exposure, 1)` (maximum 22.5).
- **Bands:** 12 or more is critical, 8 or more is high, 4 or more is medium,
  anything lower is low.
- `readiness_pct` = passing applicable requirements / applicable
  requirements, excluding `pending_commission` ones.
- `weighted_score` = 100 × (1 − sum of the risk scores of every applicable
  requirement that is not passing / sum of the maximum possible risk of every
  applicable requirement). "Not passing" includes `fail`, `partial` and
  `needs_evidence`. A requirement's maximum possible risk is
  impact × 3 × its exposure. `pending_commission` requirements are left out
  of both sums.

Store both scores and show both on the dashboard. Keep the formula in one
module (`apps/assessments/risk.py`) with unit tests, and document it in
`docs/architecture.md`.

### 9.5 Recommendations (`seed/recommendations.yaml`)

A template for each requirement (and optionally for each test), with
placeholders. For example:

- **R-31.2:** "Move {store_name} to infrastructure located in Pakistan, or
  reclassify its data with a written justification. Critical personal data
  may only be processed on servers in Pakistan (s.31(2)). Fine up to USD
  1,000,000 (s.48(3))."
- **R-7.1(d):** "Add a section to your privacy notice listing the countries
  personal data is transferred to and why (s.7(1)(d))."

| Risk band | Priority | Suggested due in |
|---|---|---|
| critical or high | p1 | 14 days |
| medium | p2 | 45 days |
| low | p3 | 90 days |

An optional AI rewrite may tailor the wording. It must never change the
legal reference or the fine amounts; the code checks that both are still
present after the rewrite, and falls back to the template if they are not.

---

## 10. Output modules

### 10.1 Checklist and evidence

- The checklist is the list of controls, grouped by Bill chapter, with
  status, owner, due date and linked evidence.
- Evidence upload accepts PDF, PNG, JPEG and DOCX, at most 20 MB each. The
  type is checked from the file's content, not only its extension. Each
  upload stores its SHA-256 hash, capture time and `retention_until`
  (default 3 years, configurable per tenant). Files are stored outside the
  web root and downloaded only through an authorised, short-lived link.
- Automatic evidence: every connector, agent, website and policy result is
  stored as JSON evidence with its hash.
- A task is created automatically for each failed or partial finding.
  Setting a task to `accepted_risk` needs a reason, an approver and an
  expiry date (a TestException).

### 10.2 Dashboard

- Readiness percentage and weighted score, with a trend line across
  assessments.
- Top 10 risks.
- Requirement status by chapter (stacked bar chart).
- Integration health: last run and errors.
- Device summary: encrypted, not encrypted, stale.
- Mismatch count.
- Open DSRs and breaches with their clocks.
- The draft-Bill disclaimer banner.

The numbers on the dashboard come from the same queries as the findings
list, so the two always match.

### 10.3 PDF report

Sections:

1. Cover: organisation, date, framework version, disclaimer.
2. Executive summary: scores, top 5 risks, mismatch count.
3. Scope: organisation flags and the number of applicable rules.
4. Findings ranked by risk: rule ID, section, status, risk band, possible
   fine, rationale.
5. Privacy policy analysis: the 9-item table.
6. Technical checks: website, identity, cloud and device summaries.
7. Remediation roadmap: recommendations by priority, with due dates.
8. Data inventory (ROPA) summary.
9. Breaches and data subject requests: counts, clocks met and missed.
10. Evidence index: title, date, hash.
11. Pending Commission rules.
12. Disclaimer and the Bill's drafting notes.

Every page carries the disclaimer in the footer. The report is generated in
the background, stored as a Report with its SHA-256 hash, and available in
English and Urdu.

### 10.4 Alerts

Alerts are raised for:

- a check changing from pass to fail;
- a new mismatch;
- a device going stale;
- a connector error;
- evidence expiring within 30 days;
- deadline clock thresholds (Section 11).

Alerts appear in an in-app list, and are emailed through SMTP when email is
configured. Each user can choose which alert types they get by email.

### 10.5 Frontend pages

Keep the 5 existing views (Assessment, Gaps, Evidence, Integrations,
Reports) and the design system. The full set of pages:

| Page | Purpose |
|---|---|
| Login, MFA setup, password reset, accept invite | Authentication |
| Onboarding | Scoping questions and the applicable-rules result |
| Dashboard | Section 10.2 |
| Questionnaire | Grouped questions, progress, evidence attachment |
| Inventory | Data stores, categories, activities, CSV import and export |
| Vendors | Vendors and transfers |
| Policy analyzer | Upload, analysis, highlighted quotes |
| Website | Scans and results |
| Integrations | Connect, run now, health (existing view, extended) |
| Devices | Agent enrolment and the device list |
| Findings (Gaps) | Ranked findings, mismatches, recommendations (existing view, extended) |
| Checklist | Controls by chapter, owners, due dates, tasks, exceptions |
| Evidence | Evidence vault, documents, policy acceptance (existing view, extended) |
| Breaches | Breach register, 72-hour clock, notification draft |
| Requests (DSR) | Request tracker with clocks |
| Reports | PDF reports and trends (existing view, extended) |
| Rulebook | Rules, definitions, drafting notes, verification status |
| Alerts | Alert list and email preferences |
| Settings | Organisation, thresholds, retention, trust page, auditor grants |
| Users | Invite, roles, deactivate |
| Audit log | Read-only, filterable |
| Trust page (public) | The controls the tenant chose to publish |

Every page follows `AGENTS.md` Section 6, works in English and Urdu
(right-to-left), and passes axe-core with no violations.

---

## 11. Privacy operations: breaches and data subject requests

These were optional in v1. They are now part of the core product, because
the 72-hour breach notice is one of the Bill's headline duties.

### 11.1 Deadline clocks (`apps/privacy_ops/clocks.py`)

One clock engine serves every deadline. Each clock type has a duration and
alert thresholds, stored in settings so they can change without a code
change.

| Clock | Starts at | Duration | Alerts |
|---|---|---|---|
| Breach notice | `aware_at` | 72 hours | 24 h, 48 h, 66 h, 72 h (overdue) |
| Access request | `received_at` | 30 days (+14 days with notice) | 50%, 80%, 100% |
| Correction request | `received_at` | 30 days (+14 days) | 50%, 80%, 100% |
| Erasure request | `received_at` | 14 days | 50%, 80%, 100% |
| Damage or distress notice | `received_at` | 21 days | 50%, 80%, 100% |
| Commencement (R-53) | `Framework.effective_date` | 6 months | 50%, 80%, 100% |

A Celery beat task checks open clocks every 15 minutes and raises each
alert once. Clocks are tested with frozen time at 0%, 50%, 80% and over
100% (an `AGENTS.md` rule).

### 11.2 Breach manager

- Records the fields in Section 6.9.
- After 72 hours, closing the breach requires a `delay_reason`.
- Generates a notification draft containing the 4 items required by
  s.13(3): nature, categories and numbers; DPO contact; likely
  consequences; measures taken or proposed. The `dpo` approves it.
- Feeds T-CLK-BREACH-72 and R-13.4.

### 11.3 DSR tracker

- Records the fields in Section 6.9. The requester is identified by a
  reference only.
- An extension needs a reason and a recorded notice to the Commission
  (R-17.2).
- A refusal needs a reason from the Bill's listed grounds (R-18, R-22).
- Feeds the T-CLK-DSR tests.

---

## 12. API

The API is DRF under `/api/v1/`, using JSON. The OpenAPI schema is at
`/api/v1/schema/`, interactive docs at `/api/v1/docs/`, and the generated
file is committed as `docs/api/openapi.yaml`.

### 12.1 Conventions

- **Authentication:** session cookie + CSRF token for the browser; a device
  bearer token for the agent only.
- **Pagination:** cursor pagination, 50 items by default and 200 at most.
- **Filtering and sorting:** query parameters, using fields from an
  allow-list.
- **Errors:** always `{"error": {"code": "...", "message": "...",
  "fields": {...}}}`, with the request ID in a header. Stack traces are
  never returned.
- **Versioning:** breaking changes go to `/api/v2/`.
- The existing `/api/status/` and `/api/categories/` move under `/api/v1/`.

### 12.2 Endpoints

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register-org`, `/auth/login`, `/auth/logout`, `/auth/mfa/setup`, `/auth/mfa/verify`, `/auth/password/reset`, `/auth/password/reset/confirm`, `/auth/invite/accept`; `GET /auth/me` |
| Users | `GET`/`POST`/`PATCH /users`; `POST /users/{id}/deactivate`; `POST /invites` |
| Scoping | `GET`/`PUT /org/scope`; `GET /org/applicable-rules` |
| Assessments | `POST /assessments`; `GET /assessments/{id}`; `POST /assessments/{id}/evaluate`; `POST /assessments/{id}/complete` |
| Questionnaire | `GET /assessments/{id}/questions`; `PUT /assessments/{id}/answers/{question_id}` |
| Inventory | CRUD `/data-stores`, `/data-categories`, `/activities`; `POST /activities/import-csv`; `GET /ropa/export` |
| Vendors | CRUD `/vendors`, `/transfers` |
| Policies | `POST /policies` (upload, url or text); `POST /policies/{id}/analyze`; `GET /policies/{id}/analysis` |
| Website | `POST /website/scan`; `GET /website/scans/{id}` |
| Integrations | `POST /integrations`; `GET /integrations`; `POST /integrations/{id}/run`; `PATCH /integrations/{id}`; `DELETE /integrations/{id}` (disables it and wipes its credential) |
| Agent | `POST /agent/enroll-code` (admin or engineer); `POST /agent/enroll`; `POST /agent/report` (device token); `GET /devices`; `POST /devices/{id}/retire` |
| Results | `GET /assessments/{id}/findings`, `/mismatches`, `/recommendations` |
| Tasks | CRUD `/tasks`; `POST /exceptions`; `POST /exceptions/{id}/approve` |
| Evidence | `POST /evidence` (multipart); `GET /evidence`; `GET /evidence/{id}/download` |
| Documents | CRUD `/documents`; `POST /documents/{id}/approve`; `POST /documents/{id}/accept` |
| Privacy ops | CRUD `/breaches`, `/requests`; `GET /breaches/{id}/notification-draft` |
| Reports | `POST /assessments/{id}/report`; `GET /reports`; `GET /reports/{id}/download` |
| Dashboard | `GET /dashboard` |
| Rules | `GET /rules`; `GET /rules/{rule_id}` |
| Alerts | `GET /alerts`; `POST /alerts/{id}/read`; `GET`/`PUT /alerts/preferences` |
| Portal | CRUD `/auditor-grants`; `GET`/`PUT /trust-page`; `GET /public/trust/{slug}` (no login) |
| Audit | `GET /audit-log` (admin and dpo only) |
| Health | `GET /healthz` (process is up), `GET /readyz` (database and Redis reachable) |

### 12.3 Role matrix

| Action | admin | dpo | engineer | employee | auditor |
|---|---|---|---|---|---|
| Read compliance data | yes | yes | yes | own tasks and policies only | yes, within an active grant |
| Edit questionnaire, inventory, vendors, policies | yes | yes | no | no | no |
| Manage integrations, devices, agent codes | yes | no | yes | no | no |
| Approve documents, exceptions, breach notices | yes | yes | no | no | no |
| Upload evidence | yes | yes | yes | for their own tasks | no |
| Manage users, settings, grants, trust page | yes | no | no | no | no |
| Read the audit log | yes | yes | no | no | no |

Every cell is covered by a positive and a negative test (an `AGENTS.md`
rule).

---

## 13. Security and operations (production readiness)

### 13.1 Authentication and sessions

- Passwords are hashed with Argon2. The minimum length is 12 characters,
  and passwords are checked against Django's common-password list and the
  user's own details.
- MFA (TOTP) is mandatory for `admin` and `dpo`, and optional for everyone
  else. Ten one-time recovery codes are issued, and only their hashes are
  stored.
- After 5 failed logins the account is locked for 15 minutes, and the
  event is logged and alerted.
- Sessions expire after 30 minutes idle and 12 hours in total. A password
  change ends all other sessions.
- Password reset tokens are single-use and expire after 1 hour. The reset
  response never reveals whether an email address exists.

### 13.2 Authorisation and tenancy

- DRF permission classes check every request (Section 12.3). Object lookups
  always go through tenant-scoped querysets, so another tenant's ID returns
  404, never the object.
- PostgreSQL row-level security on every tenant table, using a session
  setting (`app.tenant_id`) that middleware sets for each request.
  Integration tests prove that a query run without the setting returns
  nothing.

### 13.3 Data protection

- Connector credentials and MFA secrets are encrypted with MultiFernet. Keys
  can be rotated: a new key is added first, and a management command
  re-encrypts the data (`docs/runbooks/key_rotation.md`).
- TLS everywhere in production. HSTS, secure and `SameSite=Lax` cookies, a
  strict Content Security Policy, `X-Content-Type-Options`,
  `Referrer-Policy` and a frame-ancestors restriction.
- CORS is limited to the configured frontend origins.
- No personal data values from customers' systems are collected (Section 2).

### 13.4 Input handling

- Uploads: size limit, a content-based type check, a random stored file
  name, storage outside the web root, and an optional ClamAV scan in the
  Docker setup.
- Outbound fetches (policy URL, website scan): the server-side request
  forgery protections in Section 8.5.
- CSV import: values starting with `=`, `+`, `-` or `@` are escaped on
  export, to prevent formula injection.

### 13.5 Abuse protection

DRF throttling, backed by Redis:

| Endpoint group | Limit |
|---|---|
| Login, MFA, password reset | 10 per minute per IP and per account |
| Agent report | 12 per hour per device |
| Website scan and policy analysis | 20 per hour per tenant |
| Everything else | 600 per minute per user |

### 13.6 Audit and logging

- The audit log records every create, update and delete, plus logins
  (success and failure), downloads, exports, permission denials and
  settings changes.
- Application logs are JSON lines with a request ID, the tenant and the
  user ID. Passwords, tokens, credentials and personal data values are
  never logged; a logging filter removes known secret fields.
- Sentry (optional) receives errors with personal data scrubbing on.

### 13.7 Monitoring and reliability

- `/healthz` and `/readyz` are used by Docker and the load balancer.
- Celery task failures, the queue length and the time each connector run
  takes are logged, and an alert is raised when a scheduled run is missed.
- Target: the dashboard API answers in under 500 ms at the 95th percentile
  for a tenant with 10,000 resources (checked with a load test in Phase 9).

### 13.8 Backups and recovery

- Daily `pg_dump`, kept for 30 days, plus PostgreSQL point-in-time recovery
  in production. Evidence storage uses versioning and object lock.
- The restore procedure is in `docs/runbooks/backup_restore.md` and is
  tested once before release.
- Targets: at most 24 hours of data lost and at most 4 hours to restore.

### 13.9 PakComply's own compliance

PakComply processes personal data itself (user names and emails, staff
lists, device hostnames), so it must follow the Bill too:

- `docs/pakcomply_privacy.md` holds PakComply's own ROPA and privacy notice,
  linked from the login page.
- Production hosting is in Pakistan, or a documented s.31 transfer basis is
  recorded.
- **Tenant data export:** an admin can download all of their
  organisation's data as JSON and CSV files.
- **Tenant deletion:** deleting an organisation removes its data within 30
  days. Evidence under legal retention is kept until `retention_until`, then
  deleted. The deletion is logged.

### 13.10 Secure development

- `docs/threat_model.md`: a STRIDE threat model of the 9 layers, with abuse
  cases. Examples: an auditor trying to write data, a tenant guessing
  another tenant's IDs, a forged agent report, a malicious upload, a policy
  URL pointing to an internal address.
- `docs/security_requirements.md`: maps the controls in this section to
  OWASP ASVS Level 2.
- CI fails on `bandit` high findings, `pip-audit` or `npm audit` high
  vulnerabilities, secrets found by `gitleaks`, `ruff`, `mypy` or `tsc`
  errors, test failures, and coverage below the thresholds in Section 16.
- Dependencies are pinned. Dependabot (or Renovate) opens weekly update pull
  requests.

### 13.11 Deployment

- Environments: development (SQLite or Docker), staging and production
  (Docker Compose, or any container platform).
- The production image runs as a non-root user and holds no secrets. Static
  files are built at image build time, and migrations run as a separate
  release step.
- Releases use semantic versions and are recorded in `CHANGELOG.md`.
- `docs/runbooks/deploy.md` and `docs/runbooks/incident_response.md` cover
  deployment, rollback and a security incident in PakComply itself.

---

## 14. Internationalisation and accessibility

- Every UI string, question, rule summary, recommendation and report
  section exists in English and Urdu. Legal references stay in their
  original form.
- Urdu switches the layout to right-to-left (already built).
- Dates use the Asia/Karachi time zone by default, and are stored in UTC.
- WCAG 2.2 AA: keyboard access, visible focus, contrast, form labels and
  error messages linked to their fields. axe-core runs in the component
  tests and the Playwright tests.

---

## 15. Build phases (do them in order)

Each phase ends with its "Done when" checks passing, CI green, and the
documentation updated.

### Phase 0: Foundation and repairs

- Fix the existing problems in Section 18.
- Development setup: `docker-compose.yml` (PostgreSQL, Redis, MinIO) and a
  path without Docker (SQLite + inline Celery).
- Settings split (`dev`, `test`, `prod`), `.env.example`, JSON logging, the
  request-ID middleware, `/healthz` and `/readyz`.
- Authentication: registration, login, logout, MFA, invites, password
  reset, lockout, sessions.
- Roles and the permission classes in Section 12.3; tenancy; row-level
  security on PostgreSQL; the audit log.
- The safe condition evaluator in place of `eval()`.
- The frontend talks to Django through the Vite proxy, has a login screen,
  and uses MSW only in tests.
- CI pipeline (Section 13.10).

**Done when:**

- two organisations register, and each sees only its own data;
- tests prove that cross-tenant access is blocked, both through the API and
  through row-level security;
- the audit log records logins;
- an auditor gets 403 on every write;
- all existing tests pass, including the 4 IntegrationsView tests that fail
  today;
- CI is green.

### Phase 1: Rulebook, scoping, questionnaire

- YAML seed loader (`load_rulebook`) for rules, controls, tests, questions,
  recommendations, data categories and the region map.
- Onboarding UI.
- Questionnaire UI in English and Urdu.
- Questionnaire tests, the Assessment model, and the Rulebook page with
  definitions and drafting notes.

**Done when:**

- answering the scoping questions as "processor, no children" hides the
  controller-only and child rules;
- answering the questionnaire produces TestResults;
- the condition evaluator's unit tests pass, including the rejection of
  unsafe expressions;
- running the loader twice changes nothing.

### Phase 2: Rule engine, risk, recommendations, checklist, evidence

- The rule engine (Section 9.2), the risk module, recommendations, the
  findings page, tasks, TestExceptions, the checklist, documents, policy
  acceptance, and evidence upload with hashing.

**Done when:**

- a seeded demo organisation gets a ranked findings list with risk bands and
  recommendations;
- uploading evidence turns `needs_evidence` into `pass`;
- the risk unit tests pass, including the weighted score with partial
  results;
- evidence cannot be changed or deleted.

### Phase 3: Inventory, vendors, policy analyzer

- ROPA create, read, update and delete, CSV import and export, the vendor
  register and transfers.
- The policy analyzer: keyword mode first, then AI mode behind the
  `LLM_PROVIDER` setting.
- The data tests.

**Done when:**

- the fixture policy missing items (d) and (f) is reported exactly that way;
- a sensitive-data activity without explicit consent fails R-15.1;
- a vendor not named in the policy fails R-8.1;
- a made-up quote from the AI mode is dropped.

### Phase 4: Privacy operations

- The clock engine, the breach manager and its notification draft, the DSR
  tracker, the clock tests, and the Breaches and Requests pages.

**Done when:**

- the frozen-time tests at 0%, 50%, 80% and over 100% raise exactly the
  expected alerts;
- a breach past 72 hours cannot be closed without a delay reason;
- the notification draft contains all 4 items of s.13(3).

### Phase 5: Dashboard, PDF report, alerts

- The dashboard widgets, the PDF report (English and Urdu), the alert list,
  email notifications and alert preferences.

**Done when:**

- the PDF for the demo organisation contains all 12 sections and the
  disclaimer on every page;
- the dashboard numbers match the findings list;
- an alert is emailed when SMTP is configured.

### Phase 6: Website scanner, Windows agent, mismatch detector

- The scanner (HTTPS, policy link, banner, pre-ticked boxes; Playwright
  trackers if installed).
- Agent enrolment and the report endpoint; the Windows agent and its
  installer; the device tests; the Devices page; the mismatch detector.

**Done when:**

- scanning an HTTP-only test page fails R-9.2d;
- an agent report with disk encryption off fails T-DEV-DISK-ENC and, if the
  questionnaire said "yes", creates a Mismatch;
- a report from Windows Home without BitLocker gives `needs_evidence`;
- a retired device's token is rejected.

### Phase 7: Identity and cloud connectors, scheduler

- The Google Workspace, Microsoft 365 and AWS connectors, with encrypted
  credentials.
- The normalizer and snapshots for the new resource types, the Celery beat
  schedule (daily) plus "Run now", connector health and retries.

**Done when:**

- with mocked API responses (`moto` for AWS, recorded JSON for Google and
  Microsoft), the tests produce the correct results;
- a status change from pass to fail creates a Task and an Alert;
- credentials never appear in API responses or logs (tested).

### Phase 8: Portals and further platforms

- The auditor portal with time-limited grants.
- The public trust page.
- The macOS and Linux agents.
- AI rewording of recommendations (optional, behind the setting).
- Tenant data export and deletion.

**Done when:**

- an expired grant blocks the auditor;
- the trust page shows only the published controls and no evidence files;
- the macOS and Linux agents report all their checks against a mocked
  command runner;
- an export contains every tenant table.

### Phase 9: Hardening, documentation, release

- Security review against `docs/threat_model.md` and
  `docs/security_requirements.md`.
- Clean runs of `bandit`, `ruff`, `mypy` and `pip-audit`.
- A load test, and the backup-and-restore drill.
- The production Docker setup with nginx.
- The README, architecture, API, agent privacy, PakComply privacy and the
  runbooks.
- `python manage.py seed_demo`, which creates "Demo Fintech (Pvt) Ltd"
  (Section 17).

**Done when:**

- a fresh clone → `docker compose up` → `seed_demo` gives a full demo that
  works end to end;
- the Playwright end-to-end tests pass;
- the restore drill succeeds;
- the dashboard p95 target in Section 13.7 is met.

---

## 16. Testing requirements

- **Backend:** `pytest` + `pytest-django`. Fast unit tests run on SQLite;
  integration and row-level security tests run on PostgreSQL in CI.
- **Coverage:** at least 90% on the engine, the risk module, the condition
  evaluator and the clock engine; at least 80% on the other services and
  checks; at least 70% overall.
- **Unit tests:** the condition evaluator; every registered test function;
  the risk formula; the mismatch detector; the policy keyword analyzer; the
  region map; the clocks.
- **Integration tests:** the full assessment flow on the demo organisation;
  tenant isolation; the whole role matrix in Section 12.3; evidence
  immutability; audit log entries.
- **Security tests:** cross-tenant ID guessing returns 404; server-side
  request forgery attempts are blocked; oversized or wrongly typed uploads
  are rejected; secrets are not logged; throttling takes effect.
- **Connectors** are tested only with mocks (`moto`, recorded JSON). Tests
  never use real credentials.
- **Frontend:** component tests for every page, with axe-core; Playwright
  end-to-end tests for onboarding → questionnaire → findings → evidence →
  report, in English and Urdu.

---

## 17. Demo data (`python manage.py seed_demo`)

The organisation is "Demo Fintech (Pvt) Ltd": a controller that handles
sensitive data (CNIC, financial) and sends data abroad (a SaaS CRM in the
USA), with no children's data.

The seed creates:

- 6 processing activities;
- 4 data stores, one of them an AWS bucket in `eu-west-1` tagged critical,
  so it triggers R-31.2;
- 5 vendors, one without a contract;
- a privacy policy missing items (d) and (f);
- questionnaire answers of "yes" for MFA, plus mocked identity results
  showing 3 users without MFA, so a mismatch appears;
- 3 devices, one without disk encryption;
- one open breach at hour 50 of its 72-hour clock;
- two DSRs: one on time, one past 80% of its deadline;
- users for every role, with demo passwords printed to the console, for
  development only.

---

## 18. Problems in the current codebase (fix in Phase 0)

| Problem | Where | Fix |
|---|---|---|
| `eval()` decides whether a rule applies, and swallows errors | `apps/compliance/models.py`, `Requirement.is_applicable_to_tenant` | The safe evaluator (Section 8.1) |
| `get_credential` returns a placeholder token | `apps/integrations/connectors/base.py` | Encrypted credentials (Section 13.3) |
| Connectors return hard-coded sample data | `apps/integrations/connectors/` | Real connectors in Phase 7; the sample data moves into test fixtures |
| No Vite proxy; the frontend only talks to MSW mocks | `frontend/vite.config.ts`, `frontend/src/main.tsx` | Proxy `/api` to Django; MSW for tests only |
| Only 2 API endpoints exist | `apps/core/urls.py` | The API in Section 12 |
| The frontend's data model (Assessment, Answer, Gap) does not match the backend | `frontend/src/types`, `frontend/src/api` | Align with the models in Section 6 |
| The role menu sets `'auditor'`, but three views check `'reviewer'` | Assessment, Evidence and Reports views | Use the role names in Section 1 |
| T-XB-01 checks only databases | `apps/compliance/engine/checks/s9_security.py` | Check every DataStore kind (Section 8.8) |
| 4 IntegrationsView tests fail because no MSW server is set up in the tests | `frontend/src/test/` | Start the MSW server in the test setup |
| The README's explanation of those failures is wrong | `README.md` | Correct it |
| 3 high-severity `npm audit` findings (react-router, react-router-dom, follow-redirects) | `frontend/package.json` | Upgrade |
| `requirements/base.txt` allows any Django from 5.0 to 6.x | `backend/requirements/` | Pin exact versions |
| Status names differ from this spec (`needs_data`, `todo`) | `apps/compliance/models.py` | Rename with migrations (Section 6.7) |

---

## 19. Definitions (for UI help text)

Write each of these as one plain sentence on the Rulebook page, in English
and Urdu:

- personal data (s.2(z))
- sensitive personal data (s.2(kk))
- critical personal data (s.2(g))
- child (s.2(d); under 18)
- data controller (s.2(h))
- data processor (s.2(i))
- consent (s.2(f))
- personal data breach (s.2(aa))
- profiling (s.2(dd))
- significant (s.2(ll))

---

## Appendix A: Changes from v1

| Area | v1 | v2 | Why |
|---|---|---|---|
| Tech stack | FastAPI, SQLAlchemy, Alembic, Pydantic, Tailwind, JWT | Django, DRF, Django migrations, DRF serializers, CSS Modules, session cookies (JWT-style tokens only for the agent) | The project is already built on Django and the design system; `AGENTS.md` requires it. Session cookies with CSRF are safer than JWTs held in browser storage. |
| Starting point | An empty repository | The existing repository | Code already exists and is kept. |
| Names | `Organisation`, `org_id`, `transfers_abroad`, `uses_profiling`, `processes_biometric`, role `staff` | `Tenant` (shown as "Organisation"), `tenant_id`, `sends_data_abroad`, `uses_automated_decisions`, `processes_biometric_data`, role `employee` (+ `engineer`) | Keep the names already in the code and in `AGENTS.md`. |
| Rule engine (9.2) | "Worst of all results" and "automatic beats questionnaire" at the same time | One defined order: a current automatic result replaces the answer; claimed vs observed creates a mismatch; no results means `needs_evidence` | v1's steps 3 and 4 contradicted each other. |
| Mismatch (9.3) | Only "yes" answers | Any answer that claims a better result than observed | "Partial" can also overstate the real state. |
| Weighted score (9.4) | Counted only failed requirements | Counts fail, partial and needs_evidence | Otherwise partial gaps raise the score. |
| Breach and DSR | Optional extras | Core phase (Phase 4) | The 72-hour breach notice is a headline duty; `AGENTS.md` lists these as core. |
| Agent | Windows only; BitLocker assumed; `Get-HotFix` | Windows, macOS and Linux; Windows Home handled; Windows Update history; code signing | Windows Home has no BitLocker; `Get-HotFix` misses updates. |
| Rulebook | Paraphrase trusted as-is | A verification field and an "Unverified" label until checked against the Bill text | "Do not invent legal rules" needs the rule texts themselves to be checked. |
| Production readiness | Section 12 only | Section 13: sessions, lockout, key rotation, server-side request forgery protection, throttling, logging, monitoring, backups, PakComply's own privacy duties, threat model, ASVS mapping, CI gates, deployment | Needed for a release that customers can rely on. |
| Portals | Auditor portal optional | Auditor portal with grants, and a trust page, in Phase 8 | `AGENTS.md` Layer 9 includes both. |
| Phases | 0–7 | 0–9, with Phase 0 repairing the existing code | Adds privacy operations, portals and a release phase. |
| PDF report | 11 sections | 12 sections (breaches and DSRs added) | Covers the new core module. |
