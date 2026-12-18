# Phase 8 handoff: portals and further platforms

Branch: built on top of the uncommitted Phase 7 work (`phase-7/connectors-scheduler`).

## What was built

| Item | Where |
|---|---|
| Auditor grants (time-limited, scope `["all"]` or assessment IDs, revoke keeps the row) | `apps/portal/models.py`, `access.py`; enforced in `IsTenantMember` (403 `auditor_grant_inactive`) and in the assessment/report querysets (`scope_assessments`) |
| `CRUD /auditor-grants` (admin writes, DPO reads; max 365 days; only auditors of the same org) | `apps/portal/views.py` |
| Trust page: `GET/PUT /trust-page`, public `GET /public/trust/{slug}` (no login, throttled, 404 when disabled) | `apps/portal/views.py`, `services.public_trust_payload` |
| Tenant export: `GET /org/export`, a zip with `json/<table>.json` and `csv/<table>.csv` for every table with a tenant column (users included); secret columns never exported; CSV formula escaping | `apps/portal/services.build_export` |
| Tenant deletion: `GET/POST/DELETE /org/deletion` (type the org name; 30 days); daily `purge_tenants` (Celery beat 03:00, also a management command). Retained evidence (and rows it needs) kept until `retention_until`; users anonymised; then the org row goes. Every step audited | `apps/portal/services.py`, `tasks.py` |
| AI rewording of recommendations: org setting `ai_rewording` (`PATCH /org`) + `LLM_PROVIDER`. The legal reference and every amount must survive and nothing new may appear, else the template is kept; at most 40 calls per evaluation | `apps/compliance/rewording.py`, `rule_engine.evaluate` |
| macOS and Linux agents (same report shape as Windows, so the T-DEV-* checks are unchanged); installers with launchd / systemd timer | `agent/checks_macos.py`, `checks_linux.py`, `checks_posix.py`, `install_macos.sh`, `install_linux.sh`, `build_exe.md`, `docs/agent_privacy.md` |
| UI: "Portals & data" page (grants, trust page, AI toggle, export, deletion) and the public `/trust/:slug` page; en + ur strings | `frontend/src/views/PortalView.tsx`, `PublicTrustView.tsx`, `api/portal.ts` |

`AUDITOR_GRANTS_REQUIRED = True` is hard-coded in settings (not read from the environment). Test
fixtures (`make_member`) give auditors an active grant; Phase 8 tests remove it to test the block.

## Done-when evidence

| Criterion | Test |
|---|---|
| An expired grant blocks the auditor | `apps/portal/tests/test_phase8.py::GrantTests::test_expired_grant_blocks_the_auditor` |
| The trust page shows only published controls and no evidence files | `TrustPageTests::test_public_page_shows_only_published_controls_and_no_evidence` |
| macOS and Linux agents report all checks against a mocked command runner | `apps/agent/tests/test_unix_agents.py` (parsers + end to end through enrol/report) |
| An export contains every tenant table | `ExportTests::test_export_contains_every_tenant_table_without_secrets` |

## Checks run

Backend 337 passed, 9 skipped; ruff, bandit clean; `makemigrations --check` clean; OpenAPI regenerated
(`docs/api/openapi.yaml`). Frontend: tsc, oxlint clean; Vitest 98 passed; vite build OK.

## Known limits

- The dashboard is not narrowed by an auditor's assessment scope (assessments, findings, checklist
  and reports are).
- macOS/Linux binaries must be built on each OS; macOS signing needs the owner's Developer ID.
- Linux antivirus means ClamAV; without it the check is `needs_evidence`, as specified.
- Some older Vitest tests use the default 1 s `findBy` timeout and occasionally time out on a
  loaded machine; a re-run passes.
