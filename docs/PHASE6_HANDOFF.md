# Phase 6 handoff: website scanner, Windows agent, mismatch detector

BUILD_SPEC sections 8.6, 8.9, 9.3, 12.2, 13.5 and Phase 6 of section 15.

## Backend

- **Device tests**: `apps/compliance/engine/checks/devices.py` implements
  T-DEV-DISK-ENC, -FIREWALL, -AV, -PATCH-30, -SCREENLOCK and -STALE.
  - The tests read `Resource.state_json['checks']`.
  - A check the agent could not read gives `needs_evidence`, never `fail`.
  - A disk-encryption status of `unsupported` (Windows Home without BitLocker
    or Device Encryption) also gives `needs_evidence`.
  - The patch limit is set by `DEVICE_PATCH_MAX_DAYS` (default 30).
  - Older sample devices with plain booleans still work.
- **Website tests**: `checks/website.py` covers T-WEB-HTTPS, -POLICY-LINK,
  -CONSENT-BANNER, -TRACKERS-PRECONSENT, -PRETICKED and -CONTACT. Each one
  returns what the last scan stored for its code.
  - All 12 tests are now in `CHECK_REGISTRY` with a `logic_ref` in
    `seed/tests.yaml`.
- **`engine/ingest.py`**: the pipeline for one observed resource.
  - `observe()` upserts the Resource, takes a snapshot and runs the
    resource's tests (TestResults, tasks and evidence).
  - `reevaluate_current()` re-runs the rule engine on the newest assessment,
    which creates or resolves mismatches (the Phase 2 detector, section 9.3).
  - `withdraw()` marks a retired device's results `not_applicable`.
- **`apps/agent`**:
  - `AgentEnrollCode` stores only the code's hash. A code lasts 24 hours,
    has limited uses, uses the format `XXXX-XXXX-XXXX` and ignores case and
    spaces.
  - Device fields added: `agent_version`, `agent_token_hash`, `state_json`,
    `owner_email`, `enrolled_at` and `retired_at`.
    - `agent_last_check` was kept as the spec's `last_seen`, because Phase 5
      code already uses it. The API calls it `last_seen`.
  - Endpoints:
    - `POST /agent/enroll-code` (admin, engineer);
    - `POST /agent/enroll` (anonymous, `auth` throttle);
    - `POST /agent/report` (device Bearer token, 12 reports per hour per
      device, 64 KB maximum, only known check keys accepted);
    - `GET /devices` (admin, dpo, engineer, auditor);
    - `POST /devices/{id}/retire` (admin, engineer).
  - Retiring a device clears its token hash, so the token gets 401.
  - Lookups by code or token run under `rls_bypass`; writes run under
    `tenant_scope(device.tenant)`.
- **`apps/website`**:
  - `WebsiteScan`, plus `scanner.py`, `trackers.py` and `cmp_signatures.py`.
  - The scanner:
    - reuses the policy analyzer's public-address check on every hop;
    - respects `robots.txt`;
    - makes at most 3 redirects;
    - treats missing HSTS as `partial`, and HTTP only or a bad certificate as
      `fail`.
  - The tracker check uses Playwright when it is installed (5 seconds, no
    clicks, private addresses blocked). Without Playwright it gives
    `needs_evidence`. A child-directed site notes R-14.5.
  - A privacy policy link that is found is fetched and sent to the policy
    analyzer, unless its text is unchanged.
  - Endpoints:
    - `POST /website/scan` (admin, dpo, engineer; 1 to 5 URLs; 20 per hour
      per tenant);
    - `GET /website/scans` and `GET /website/scans/{id}`.
  - Scans run synchronously until the Phase 7 scheduler exists.
- **Migrations**: inventory 0005 (Device fields and the `website` resource
  type), agent 0001 and website 0001. `docs/api/openapi.yaml` was
  regenerated.

## Windows agent (`agent/`)

- `pakcomply_agent.py`: the commands are `enroll`, `report`, `show` (prints
  the payload without sending it) and `version`.
  - It uses the standard library only and accepts HTTPS only (plain HTTP
    only for localhost).
  - The config is stored in `%ProgramData%\PakComply\agent.json`.
- `checks_windows.py`: the PowerShell commands from section 8.9, with
  JSON-parsing functions that are tested on every OS.
  - Disk encryption tries BitLocker, then Device Encryption, then
    `unsupported`. An access-denied error gives `unknown` instead.
  - Patch date comes from the Windows Update COM history, with `Get-HotFix`
    as a fallback.
- `install_windows.ps1` (needs admin):
  - shows `agent_privacy.md` and asks for consent;
  - copies the exe and enrols the computer;
  - limits the token folder to SYSTEM and Administrators;
  - adds a scheduled task that runs every 6 hours as SYSTEM.
  - `-Uninstall` removes it.
- `build_exe.md` covers PyInstaller and Authenticode signing. The
  certificate comes from the owner.
- Docs: `docs/agent_privacy.md`.
- Smoke test: on a Windows 10 Home PC, without admin rights, `show` reported
  every check, and disk encryption was `unknown` as expected.

## Frontend

- `DevicesView` (`/devices`): create an enrolment code (admin, engineer), see
  the device list with each T-DEV result, and retire a device after
  confirmation.
- `WebsiteView` (`/website`): scan up to 5 addresses with a child-directed
  option, and see the results for each check. Auditors can read but not scan.
- `api/devices.ts` and `api/website.ts`; navigation items; English and Urdu
  strings.

## "Done when" checks

- An HTTP-only page fails R-9.2d. A "yes" to Q-SEC-13 then becomes a mismatch
  (`apps/website/tests/test_phase6_website.py`).
- Disk encryption off fails T-DEV-DISK-ENC, and a "yes" to Q-SEC-09 creates a
  Mismatch (`apps/agent/tests/test_phase6_agent.py`).
- Windows Home without BitLocker gives `needs_evidence`. This is also tested
  end to end through the real agent code in `test_windows_agent.py`.
- A retired device's token is rejected with 401.

## Local results

- Backend:
  - pytest: 282 passed, 9 skipped;
  - ruff (including `agent/`), bandit and `manage.py check`: clean;
  - `makemigrations --check`: no changes;
  - the OpenAPI schema is current.
- Frontend:
  - Vitest: 95 passed;
  - tsc, oxlint and build: clean;
  - npm audit: 0 vulnerabilities.
- The PostgreSQL row-level security tests run only in CI. They depend on the
  `fix/ci-green` fix (`apps/core/models.py`).

## Open

- Playwright is optional and not in the requirements. To turn on tracker
  detection, run `pip install playwright` and `playwright install chromium`
  on the server.
- The macOS and Linux agents (Phase 7) are still to do. Release signing needs
  the owner's certificate.
- Scans and reports re-evaluate the assessment inline. Move this to Celery
  with the Phase 7 scheduler.

## Next

Phase 7: identity and cloud connectors, and the scheduler.
