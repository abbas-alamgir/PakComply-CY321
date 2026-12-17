# Phase 3 handoff: inventory, vendors, policy analyzer

Built to BUILD_SPEC sections 6.5, 8.3–8.5 and 15 (Phase 3).

## Backend (`apps/inventory`)

- **Models** (migration `0004_phase3_ropa_vendors_policy`): DataStore extended (kind, provider, country,
  nullable `in_pakistan` / `encrypted_at_rest`, location attestation); new ProcessingActivity, Vendor,
  CrossBorderTransfer, PolicyDocument (the notice register, one row per version) and PolicyAnalysis.
- **API** (`urls.py`, `views.py`): CRUD `/data-stores`, `/data-categories` (global seed list is read-only),
  `/activities`, `/vendors`, `/transfers`; `GET|POST /activities/import-csv` (template / import);
  `GET /ropa/export`; `POST /policies`, `GET /policies/{id}`, `POST /policies/{id}/analyze`,
  `GET /policies/{id}/analysis`. Lists are plain arrays. Admin and DPO write; engineer and auditor read;
  employees get 403; another organisation's record is 404 and cannot be linked.
- **CSV import** checks every row first and returns errors by row number; nothing is saved if any row fails.
  Export neutralises spreadsheet formulas.
- **Data tests** (`data_tests.py`): T-INV-*, T-VEN-*, T-XB-BASIS. Run after every inventory write and before
  each evaluation. Deleted records get a `not_applicable` result so they stop counting.
- **Policy analyzer** (`policy_analyzer.py`, `keyword_rules.py`): PDF (pypdf), DOCX (python-docx) or URL
  (httpx + BeautifulSoup; at most 3 redirects, public addresses only, 15 s timeout). Keyword mode always works;
  AI mode runs only when `LLM_PROVIDER=anthropic` (key from `ANTHROPIC_API_KEY`, model from `LLM_MODEL`).
  Every AI quote is checked against the text and dropped if absent; an AI failure falls back to keywords.
  Vendors are matched by fuzzy name (0.85) to set `listed_in_notice` unless a person set it (`manual`).
  Writes T-POL-NOTICE-ITEMS, T-POL-LANGUAGE and two new tests, T-POL-WITHDRAWAL (R-6.4) and
  T-POL-GRIEVANCE (R-28.1), added to `seed/tests.yaml` and `seed/controls.yaml`.
- New pinned dependencies in `requirements/base.txt`: pypdf, python-docx, httpx, beautifulsoup4, langdetect.

## Frontend

- `/inventory` (activities with CSV import/export, vendors, transfers) and `/policy` (add a notice by text,
  URL or file; the 9 items with status and highlighted quotes; unnamed vendors). Strings in en and ur.

## "Done when" checks (all automated, `apps/inventory/tests/test_phase3_api.py`)

- Fixture policy missing (d) and (f) is reported exactly that way.
- Sensitive-data activity without explicit consent fails R-15.1.
- Vendor not named in the policy fails R-8.1.
- A made-up AI quote is dropped.

## Local results

Backend: 203 passed, 9 skipped (PostgreSQL only); ruff, bandit, `makemigrations --check` and the
OpenAPI check are clean. Frontend: 82 tests passed, tsc and oxlint clean, build OK.

Note for Windows: run Vitest from a shell that uses `C:` (PowerShell). From Git Bash (`/c/...`) every test file
fails with "Vitest failed to find the runner", because of the drive-letter case.
