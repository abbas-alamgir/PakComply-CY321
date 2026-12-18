# Security requirements mapped to OWASP ASVS 4.0 Level 2

| ASVS area | Requirement | How PakComply meets it |
|---|---|---|
| V2 Authentication | 2.1.1 passwords ≥ 12 chars; 2.1.7 breached/common check | Django validators: length 12, common-password and similarity checks |
| V2 | 2.2.1 anti-automation | Lockout after 5 failed logins for 15 min; login throttle 10/min |
| V2 | 2.8 one-time passwords | TOTP via `pyotp`, mandatory for admin and DPO; 10 hashed recovery codes |
| V3 Sessions | 3.3.1/3.3.2 logout and timeouts | 30 min idle, 12 h absolute; password change ends other sessions |
| V3 | 3.4 cookie attributes | Secure, HttpOnly session cookie, SameSite=Lax, HSTS in production |
| V4 Access control | 4.1.1 enforced server-side | DRF permission classes on every view; UI hiding is never relied on |
| V4 | 4.2.1 IDOR protection | Tenant-scoped querysets (404) + PostgreSQL row-level security |
| V5 Validation | 5.2.6 SSRF | Public-host check on policy URL fetch and website scan |
| V5 | 5.3.x output encoding / CSV injection | React escapes output; CSV export escapes `= + - @` |
| V6 Cryptography | 6.4.1 key management | MultiFernet keys from the environment; rotation command and runbook |
| V7 Logging | 7.1.1 no secrets in logs | `core/logfilters.py` removes secret fields; JSON logs with request ID |
| V7 | 7.2 audit of security events | Audit log: logins, denials, exports, downloads, every write |
| V8 Data protection | 8.3.4 sensitive data inventory | PakComply's own ROPA in `docs/pakcomply_privacy.md` |
| V9 Communications | 9.1.1 TLS everywhere | nginx TLS 1.2/1.3 only, HTTP → HTTPS redirect |
| V10 Malicious code | 10.3.2 dependency integrity | Pinned requirements, `pip-audit`, `npm audit`, gitleaks in CI |
| V12 Files | 12.1.1 size limit; 12.2.1 content type | 20 MB cap, content sniffing, random names, no direct serving |
| V13 API | 13.2.3 CSRF for cookie-based APIs | Django CSRF on every unsafe method |
| V14 Configuration | 14.1 build and deploy | Production settings refuse to start without required secrets; DEBUG off |

## Verification runs (Phase 9)

| Check | Result |
|---|---|
| `ruff check .` | clean |
| `bandit -c pyproject.toml -r apps config` | no findings |
| `pip-audit` / `npm audit --audit-level=high` | run in CI on every pull request |
| pytest (SQLite locally, PostgreSQL + RLS in CI) | see `docs/PHASE9_HANDOFF.md` |
| Playwright E2E (3 tests incl. auditor 403) | pass |
| Dashboard load test, 10,000 resources | p95 285 ms (target < 500 ms), dev server + SQLite |
