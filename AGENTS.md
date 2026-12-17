# AGENTS.md — PakComply Project Architecture & Engineering Guidelines

## 1. Project & System Overview

**PakComply** is an automated, continuous data protection compliance assessment and management platform for Pakistani organizations, modelled on modern automated compliance architectures (such as Vanta), specifically engineered for:
1. **Pakistan Personal Data Protection Bill (PDPB), 2023 (Draft)**
2. **PKCERT Mandatory Data Protection Measures for Organizations Handling PII (2025 Advisory)**

Unlike purely technical security-configuration scanners (e.g. SOC 2 checkers), PakComply addresses both technical security safeguards (PDPB s.9) and legal/privacy operational requirements (data inventories, ROPA, consent ledgers, notice registers, DSR management with statutory deadline clocks, breach notifications within 72 hours, and cross-border transfer controls).

---

**Product scope and build plan:** [docs/BUILD_SPEC.md](docs/BUILD_SPEC.md) (v2) is the full specification: rulebook, data models, modules, API, security and operations, and the build phases 0–9. This file holds the standing engineering rules. If the two disagree, stop and ask the project owner.

---

## 2. Chosen Technology Stack

Do not change this stack without the project owner's approval. The full library list is in `docs/BUILD_SPEC.md` Section 3.

* **Backend**:
  * **Framework**: Python 3.14 + Django 6.1 + Django REST Framework (DRF) 3.18
  * **CORS & Middleware**: `django-cors-headers`
  * **Database (Now)**: SQLite (`db.sqlite3`) for local rapid development and zero-dependency testing.
  * **Database (Production Target)**: PostgreSQL 16+ with Row-Level Security (RLS) for hard tenant data isolation; secrets encrypted with MultiFernet (rotatable keys).
  * **Task & Job Queue**: Celery + Redis with `django-celery-beat` for scheduled connector syncs, scans, deadline clocks and test runs. Without Redis in development, tasks run inline (`CELERY_TASK_ALWAYS_EAGER`).
  * **Object Storage**: Local `MEDIA_ROOT` in development; S3-compatible storage (MinIO / S3 via `django-storages`) with object lock (WORM) and SHA-256 integrity hashing for the Evidence Vault.
  * **Auth**: Django session cookies + CSRF for the browser, Argon2 password hashing, TOTP MFA (`pyotp`); per-device bearer tokens (hash stored) for the agent only.
  * **API schema**: `drf-spectacular`, served at `/api/v1/schema/` and committed as `docs/api/openapi.yaml`.
  * **Reports**: WeasyPrint (HTML → PDF).
  * **Testing & quality**: `pytest` + `pytest-django`, `factory_boy`, `time-machine`, `moto`, `respx`; `ruff`, `mypy` + `django-stubs`, `bandit`, `pip-audit`.
* **Frontend**:
  * **Framework**: React 19 + TypeScript + Vite 8
  * **State & Querying**: TanStack React Query v5, Axios
  * **Forms & Validation**: React Hook Form, Zod
  * **UI & Styling**: CSS Modules with design tokens (`tokens.css`) and shared primitives (`ui.module.css`), Radix UI Primitives, Recharts. Fonts self-hosted via `@fontsource` (Instrument Serif, Inter). Design rules: section 6.
  * **Mocking**: Mock Service Worker (MSW v3) — used *only* for frontend unit/mock testing. Production and development API traffic proxies to the Django backend.
  * **Localization**: `react-i18next` with bilingual support: English (`en`) and Urdu (`ur`) featuring automated LTR/RTL layout switching.
  * **Accessibility (a11y)**: WCAG 2.2 AA compliant, validated using `axe-core`.
  * **End-to-end tests**: Playwright.
* **Agent**: Python packaged with PyInstaller, one executable per OS (Windows first, then macOS and Linux). Reads settings only.
* **Operations**: Docker Compose (api, worker, beat, postgres, redis, minio, frontend; nginx in production), gunicorn, GitHub Actions CI.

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

## 4. Build Phases

All phases are in scope for the production release. Build them in order; each has "Done when" checks in `docs/BUILD_SPEC.md` Section 15 that must pass before the next phase starts.

| Phase | Scope |
|---|---|
| 0 | Foundation and repairs: fix the known problems (spec Section 18), auth + MFA, roles, tenancy + PostgreSQL RLS, audit log, safe condition evaluator, Vite proxy to Django, CI |
| 1 | Rulebook YAML + loader, onboarding/scoping, bilingual questionnaire, Assessment |
| 2 | Rule engine, risk scoring, recommendations, findings, tasks, exceptions, checklist, evidence upload, documents |
| 3 | ROPA inventory (CSV import/export), vendors + transfers, privacy policy analyzer (keyword, then optional AI), data tests |
| 4 | Privacy operations: deadline clock engine, breach manager (72 h), DSR tracker (30 / +14 / 14 / 21 days) |
| 5 | Dashboard, PDF report (English and Urdu), alerts + email |
| 6 | Website scanner, Windows agent + enrolment, device tests, mismatch detector |
| 7 | Google Workspace, Microsoft 365 and AWS connectors, normalizer, Celery beat schedule, connector health |
| 8 | Auditor portal (time-limited grants), public trust page, macOS + Linux agents, tenant export and deletion |
| 9 | Hardening, threat model, ASVS mapping, load test, backups, production Docker, docs, `seed_demo`, end-to-end tests |

Clock alerts: DSR and commencement clocks alert at 50%, 80% and 100%; the breach clock alerts at 24 h, 48 h, 66 h and 72 h. PakComply does not host a consent ledger of customers' data subjects; it checks that the customer keeps proof of consent (data minimisation, spec Section 2).

---

## 5. Non-Negotiable Engineering Rules

1. **Every Change Needs Tests**:
   * No backend model, serializer, or view is merged without automated unit tests.
   * Every role permission must be explicitly asserted with positive and negative test cases.
   * Deadline clocks must be tested with frozen/mocked time across 0%, 50%, 80%, and 100%+ intervals.
   * Frontend components must pass Vitest, React Testing Library, and axe-core accessibility checks.
2. **No Secrets in Code**:
   * API keys, tokens, signing secrets, and database credentials must never be committed to source code.
   * Connector credentials entered by a tenant are stored only Fernet-encrypted (key from the environment); platform secrets come from environment variables or a secrets vault.
   * Django `SECRET_KEY` and third-party secrets are loaded from `.env` or system environment.
3. **Roles Enforced Server-Side**:
   * Authorization must never rely on client-side state or UI hiding.
   * DRF permission classes (`IsAuthenticated`, `IsComplianceLead`, `IsAuditorReadOnly`, `IsITStaffViewer`) validate every single HTTP request, following the role matrix in `docs/BUILD_SPEC.md` Section 12.3.
   * **Roles** are exactly `admin`, `dpo`, `engineer`, `employee`, `auditor` (backend and frontend). Do not use `reviewer`.
   * **Auditor (`auditor`)**: Read-only access to compliance artifacts, tests and evidence, only within an active, time-limited grant. Any `POST`, `PUT`, `PATCH`, or `DELETE` attempt by an Auditor must return HTTP `403 Forbidden`.
   * **Tenant Isolation**: Users can only query or mutate rows where `tenant_id == request.user.tenant_id`. Cross-tenant queries are blocked at the ORM / view queryset level, and by PostgreSQL row-level security in production. Another tenant's object ID returns 404.
4. **Evidence Immutability**:
   * Evidence records are write-once. Updates and deletions are forbidden.
   * Every evidence upload requires a calculated SHA-256 fingerprint, capture timestamp, and retention duration.
5. **Rules Are Data, Evaluated Safely**:
   * Rule text, conditions, penalties and mappings live in `backend/seed/*.yaml`, not in code.
   * Never use Python `eval()` or `exec()` on rule conditions or any other data; use the safe evaluator in `apps/core/conditions.py`.
   * Do not invent legal rules. Rules stay marked "unverified" until checked against the Bill text in `docs/legal/`.
   * Commission-defined items report `pending_commission`, never `fail`.
6. **Metadata Only**:
   * Connectors, the website scanner and the agent never read personal data values, file contents, passwords, emails or browsing history.
   * Connector credentials are read-only, encrypted with Fernet, never returned by the API and never logged.
7. **Draft Bill Disclaimer**: Every report and dashboard shows: "Readiness assessment against the draft Personal Data Protection Bill, 2023. Not legal advice. Not proof of legal compliance."
8. **Append-Only Audit Log** of every create, update, delete, login, download and export.

---

## 6. Frontend Design System

The UI follows one design language: **minimalist enterprise SaaS, a soft purple identity, and editorial typography**. Mostly neutral surfaces, generous whitespace, serif headings, sans-serif interface text, and purple saved for the brand and important actions. It is PakComply's own identity: never use another company's name, logo, copy or imagery.

Every frontend change must follow this section. If a change needs something this section doesn't cover, add the token or rule here in the same change.

### 6.1 Where the system lives

| File | Purpose |
|---|---|
| `frontend/src/styles/tokens.css` | Every colour, font, size, spacing, radius and focus value, as CSS custom properties. Also holds the base element styles and the global `.sr-only` class. |
| `frontend/src/styles/ui.module.css` | Shared primitives: `page`, `primaryButton`, `secondaryButton`, `compact`, `tableCard`, `table`, `cellTitle`, `cellMeta`, `numCell`, `input`, `select`, `textarea`, `field`, `fieldLabel`, `fieldHint`, `fieldError`, `toolbar`, `tag`, `code`, `successNotice`, `errorNotice`, `quietNotice`, `sectionTitle`, `sectionLead`; radio groups `fieldset`, `legend`, `choices`, `choicesStacked`, `choice`, `choiceInput`, `choiceText`, `choiceHint`; segmented tabs `tabList`, `tabButton`, `activeTab` (or Radix `data-state='active'`); `progressTrack`, `progressFill`. |
| `frontend/src/styles/chartTheme.ts` | Recharts colours. They mirror `tokens.css` because Recharts needs literal values. Keep the two files in sync. |
| `frontend/src/components/PageHeader.tsx` | Standard page header: serif title, description, optional actions. |
| `frontend/src/components/TopNav.tsx` | The top navigation bar. |
| `frontend/src/components/AuthLayout.tsx` | Frame for every signed-out screen (sign in, register, reset, invite, MFA setup): wordmark, one white card, the disclaimer. |
| `frontend/src/components/ResultBadge.tsx` | A test-result status (pass, fail, partial, needs evidence, not applicable, pending Commission) drawn with the `StatusBadge` colour and shape. |
| `frontend/src/auth/forms.tsx` | `TextField` (label, hint and error wired with `aria-describedby`) and `FormError`. Use them for every form field. |

Rules:
* **No hard-coded values in components.** No hex colours, font names, pixel radii or `style={{ color: ... }}` in `.tsx` or `.module.css`. Use a token, and add one to `tokens.css` if it doesn't exist.
* **Reuse primitives.** Import `ui` from `styles/ui.module.css` for buttons, tables, fields, tags and notices. A view's own module holds only layout that is specific to that view.
* **New pages** wrap their content in `ui.page` and start with `<PageHeader>`, then `<DisclaimerNotice />`.

### 6.2 Colour

| Token | Value | Use |
|---|---|---|
| `--color-primary` | `#5B00C9` | Primary buttons, focus ring, selected-tile outline |
| `--color-primary-hover` / `--color-brand-deep` | `#270D45` | Primary hover, logo, all text on lavender |
| `--color-lavender` | `#9392F3` | The Assessment hero background **only** |
| `--color-lavender-light` | `#BDBBFA` | Secondary accents, chart soft series |
| `--color-lavender-tint` | `#EEEDFD` | Active nav link, selected rows and tiles, statutory quotes |
| `--color-background` | `#FCFCFA` | Page background |
| `--color-surface` | `#FFFFFF` | Nav, tables, drawers, panels |
| `--color-card` | `#E8E8E4` | Feature-card preview areas, tab track |
| `--color-subtle` | `#F4F4F1` | Table headers, hovers, quiet notes |
| `--color-heading` | `#25232A` | Headings and data text |
| `--color-body` | `#66666B` | Descriptions and secondary text |
| `--color-border-control` | `#8A8990` | Outlines of inputs, selects and textareas |

* **Purple is rare.** Most of the screen is white, off-white or grey. Purple is for the logo, primary actions, the one hero, and selected states. Don't use it for decoration, section backgrounds or body text.
* **Status colours are separate from brand colours.** Compliance status always uses `--color-met`, `--color-partial`, `--color-gap` and `--color-not-assessed`, each paired with a shape icon (`StatusBadge`). Never show status with purple, or with colour alone.
* **Contrast (WCAG 2.2 AA) is verified, not assumed.**
  * White text on lavender is 2.75:1 and fails. Text on `--color-lavender` must be `--color-brand-deep` (6.2:1).
  * Form-field outlines must use `--color-border-control` (3.4:1), never the light grey `--color-border`.
  * Status colours on `--color-card` grey fail. Put status badges on a white chip when they sit inside a grey card.
  * Check any new colour pair before using it: 4.5:1 for text, 3:1 for UI boundaries and focus rings.

### 6.3 Typography

* **Headings** (`h1`–`h4`): `--font-heading`, Instrument Serif, weight 400. Never bold a serif heading.
* **Interface and body**: `--font-body`, Inter (variable), weights 400–600.
* **Code identifiers** (check codes, ARNs, env-var names, scopes): `--font-mono` via `ui.code`. Don't use mono for ordinary labels.
* **Scale**: hero `--text-hero` (44–72px), page title `--text-page` (36–52px), card or section title `--text-card` (26px), lead `--text-lead` (17px), body `--text-body` (15px), nav, buttons and tables `--text-ui` (14px), small `--text-small` (13px), label `--text-label` (12px).
* **Sentence case everywhere.** No all-caps labels, table headers or status pills, and no tracked-out eyebrow text.
* **Urdu.** Under `[dir='rtl']`, both font tokens switch to `--font-urdu` (Nastaliq) with a 2.0 line height, because Instrument Serif and Inter have no Urdu glyphs. Use logical properties (`margin-inline-start`, `border-start-start-radius`, `inset-inline-end`) so layouts mirror automatically.
* **Fonts are self-hosted** through `@fontsource`. Never load fonts from Google Fonts or another CDN: it leaks users' IP addresses to a third party, which a data-protection product must not do.

### 6.4 Layout and spacing

* **App shell**: a sticky white `TopNav`, 76px high. Logo and organisation name on the left, page links in the centre; the signed-in user's name and role, the language toggle and Sign out on the right. The role always comes from the server (`/api/v1/auth/me`); there is no role picker. Below 1240px the links move to a second scrollable row.
* **Content**: `ui.page` gives a max width of 1340px, gutters of `--gutter` (5vw, clamped 20–64px), and a 32px vertical gap between blocks. Space blocks with that gap, not with margins on components.
* **Spacing scale**: multiples of 4px (`--space-1` to `--space-20`). Card padding is 20–24px, the gap between cards is 20px, and page-top padding is 48px.
* **Responsive**: three-column card grids drop to two columns at 1024px and one at 680px. Wide tables scroll sideways inside `ui.tableCard`. They never squeeze below a readable width.

### 6.5 Components

| Element | Rule |
|---|---|
| Buttons | Pill-shaped (`--radius-pill`), 44px high (36px with `ui.compact`). Primary is purple with white text and darkens on hover. Secondary is white with a light-grey outline and turns grey on hover. Don't add a `→` to button text. Name the action: "Save answers", not "Submit". |
| Cards and tables | White surface, 1px `--color-border` edge, `--radius-card` (16px), no shadow. Separate sections by background colour, not shadows or heavy outlines. |
| Feature cards | A grey (`--color-card`) preview area with 16px radius, above a serif title and a short description or `<dl>`. The preview shows real product information, such as a connector's read-only scopes, never stock imagery. |
| Hero | Only one in the app, on the Assessment home page. It uses a lavender background with `--radius-hero` bottom corners and a dotted wave pattern. It holds a centred serif title, deep-purple text, and a browser-window mockup (white 1px border, `--radius-window`, three dots) containing the live product. Don't add heroes to other pages. |
| Tabs | A segmented pill control on a `--color-card` track. The selected tab is charcoal (`--color-heading`) with white text. |
| Inputs | Single-line fields and selects are pills. Textareas and file drop zones use `--radius-field`. Outlines always use `--color-border-control`. |
| Drawers | A white panel with rounded leading corners, a serif title, and a secondary pill Close button. |
| Notices | The mandatory `DisclaimerNotice` is a quiet grey pill on every page. Use `ui.successNotice` for confirmations and `ErrorState` for failures. Error messages say what went wrong and how to fix it. |

### 6.6 Motion

* No animation on page load: no entrance effects, and no chart draw-in (`isAnimationActive={false}` on Recharts series).
* Transitions only answer a user action, such as hover, selection, or opening a drawer. Keep them to 0.15–0.25s.
* `prefers-reduced-motion` disables all motion. This is handled globally in `tokens.css`.

### 6.7 Checklist for any UI change

1. Only tokens and `ui` primitives are used. No new hard-coded colours, fonts or radii.
2. Every new colour pair passes WCAG AA, and text on lavender is deep purple.
3. Keyboard focus is visible, and every control has a label (`.sr-only` is fine).
4. The layout works at 390px, at 1440px, and in Urdu (RTL).
5. New user-facing strings exist in both `en.json` and `ur.json`.
6. `npx tsc --noEmit` passes, and Vitest with axe-core reports no serious or critical violations.
