# PakComply threat model (STRIDE)

Scope: the 9 layers in AGENTS.md as built in Phases 0–8. Each row says what could go wrong,
what stops it in the code, and the test that proves it.

## Assets

Tenant compliance data (ROPA, findings, breaches, requests), evidence files, connector
credentials, MFA secrets, user accounts, the audit log, agent device tokens.

## Trust boundaries

1. Browser → nginx → Django API (session cookie + CSRF).
2. Device agent → `/api/v1/agent/*` (bearer device token).
3. Django → customer cloud / identity APIs (read-only credentials, encrypted at rest).
4. Django → the public internet (policy URL fetch, website scanner).
5. Django → PostgreSQL (plain role, row-level security) and object storage.

## STRIDE by layer

| Layer | Threat (STRIDE) | Control | Where / test |
|---|---|---|---|
| 9 Portals & API | **S**: stolen password | Argon2, 12-char minimum, lockout after 5 failures, TOTP MFA for admin/DPO | `tenancy/services.py`, `tenancy/tests/test_auth_api.py` |
| 9 | **T**: CSRF on a write | Django CSRF + SameSite=Lax cookies, trusted origins only | `config/settings/base.py`; E2E test sends a real CSRF token |
| 9 | **E**: auditor writes data | `AuditorReadOnly` permission returns 403 on POST/PUT/PATCH/DELETE; grant expiry | `core/permissions.py`, `portal/tests/test_phase8.py`, `frontend/e2e/demo.e2e.ts` |
| 9 | **I**: tenant guesses another tenant's ID | Tenant-scoped querysets give 404; PostgreSQL RLS as a second wall | `core/rls.py`, `core/tests/test_rls.py` |
| 9 | **D**: login flooding | DRF throttles (10/min login, 600/min general) in Redis | `config/settings/base.py` |
| 1 Connectors | **I**: leaked cloud credentials | MultiFernet encryption, key rotation command, read-only scopes | `core/crypto.py`, `rotate_fernet_keys` |
| 1 | **T**: forged agent report | Per-device token (hash stored), 12 reports/hour, size cap, schema check | `agent/views.py`, `agent/tests/test_phase6_agent.py` |
| 4 Test engine | **T**: false "pass" by answering yes | Mismatch detector compares answers with automatic results | `compliance/rule_engine.py` |
| 6 Privacy ops | **R**: someone denies approving a breach notice | Audit log of every write, approver stored on the breach | `core/audit.py`, `privacy_ops/models.py` |
| 6 | **I**: requester identity leaked from DSR list | DSR stores a reference only, never the requester's identity | `privacy_ops/models.py` |
| 7 Evidence | **T**: evidence edited after upload | `save()`/`delete()` refuse changes; SHA-256 hash; DB trigger on PostgreSQL | `evidence/models.py`, `evidence/tests` |
| 7 | **E**: malicious upload | Size limit, content sniffing, random file name, served only via the API | `evidence/services.py` |
| 3/6 | **S/I**: policy URL or website scan points to an internal address (SSRF) | Public-host check on every hop, no redirects to private ranges | `inventory/policy_analyzer.py::_check_public_host`, `website/scanner.py` |
| All | **I**: secrets in logs | Logging filter strips known secret fields | `core/logfilters.py` |

## Abuse cases checked

1. Auditor tries `POST /api/v1/breaches` → 403 (unit test + Playwright test).
2. Tenant A requests tenant B's finding UUID → 404 (RLS tests).
3. Agent sends a report with an old or unknown token → 401.
4. User uploads a `.exe` renamed to `.pdf` → rejected by content check.
5. Policy URL `http://169.254.169.254/` → refused before any request is made.

## Residual risks

- No ClamAV scan of uploads in the default stack (optional per spec).
- macOS agent signing needs the owner's Developer ID.
- The AI rewording / policy LLM mode sends notice text to the chosen provider when switched on.
