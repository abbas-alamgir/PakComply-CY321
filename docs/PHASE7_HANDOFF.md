# Phase 7 handoff: identity and cloud connectors, scheduler

Branch `phase-7/connectors-scheduler`, stacked on `phase-6/scanner-agent`.

## What was built

| Area | Where |
|---|---|
| Google Workspace connector (Directory API `users.list`, scope `admin.directory.user.readonly`, service account + domain-wide delegation, RS256 JWT signed with `cryptography`) | `backend/apps/integrations/connectors/google_workspace.py` |
| Microsoft 365 connector (Graph v1.0 `/users` + `reports/authenticationMethods/userRegistrationDetails`, client credentials; app permissions `User.Read.All`, `AuditLog.Read.All`) | `connectors/microsoft365.py` |
| AWS connector (boto3; S3 location, encryption, public access block, policy status; RDS in each region; IAM role + external ID or access key; `SecurityAudit` policy) | `connectors/aws.py` |
| Error mapping: HTTP 429/5xx and AWS throttling → `TransientConnectorError` (retried); 401/403/denied → `ConnectorError` (marks the integration `error`) | `connectors/base.py` |
| One run: connector → `ConnectorRun.raw_json` → normalizer → Resources and snapshots → tests → Tasks → findings and mismatches → alerts. Resources no longer reported are withdrawn. DataStores are synced with the country from `seed/region_country_map.yaml`, without overwriting the organisation's classification | `apps/integrations/sync.py` |
| Celery app, beat schedule (connectors daily at 02:00 PKT, clocks every 15 min), retries (3, exponential backoff with jitter) | `config/celery.py`, `config/settings/base.py`, `apps/integrations/tasks.py` |
| API: `GET/POST /integrations`, `GET/PATCH/DELETE /integrations/{id}`, `POST /integrations/{id}/run` (Run now, 30/hour per organisation), `GET /integrations/{id}/runs` | `apps/integrations/views.py`, `urls.py`, `serializers.py` |
| New checks: T-IDP-ADMIN-MFA, T-IDP-ADMIN-COUNT (limit `IDP_MAX_ADMINS` or `config_json.max_admins`), T-CLD-RDS-PUBLIC. Suspended users are `not_applicable`; unknown values give `needs_evidence`; a public bucket policy fails T-CLD-S3-PUBLIC; T-XB-01 uses the region map for live resources | `apps/compliance/engine/checks/s9_security.py`, `registry.py`, `seed/tests.yaml` |
| Integration fields: `schedule`, `last_run_at`, `consecutive_failures`, status `disabled`, a computed `health` (ok, stale after 2 days, error, disabled, not_run); `ConnectorRun` model | `apps/integrations/models.py`, migration `0004` |
| Frontend: the Connectors page at `/integrations` (add, Run now, disable, health, last error) replaces the old mock-only page | `frontend/src/views/ConnectorsView.tsx`, `src/api/integrations.ts` |

## Credentials

- The credential is a JSON object, validated per type, Fernet-encrypted, write-only in the API and never returned.
- `DELETE` disables the integration and wipes the credential. Re-enabling needs a new credential.
- Error messages are scrubbed of every credential value. An unexpected exception's text is never stored. Logs carry only the integration ID, its type and the scrubbed message.
- Fixed endpoints only: the Google token URL is never taken from the key file. Microsoft next-page links must be Graph links. The tenant ID, role ARN and regions are checked against patterns.

## Running it

- Development needs no Redis: tasks run inline (`CELERY_TASK_ALWAYS_EAGER` defaults to on in `dev`).
- With a broker: `celery -A config worker -B -l info` (Redis from `docker-compose.yml`).
- AWS role connectors are assumed with PakComply's own AWS identity (the standard AWS env vars or an instance role).

## Tests

`apps/integrations/tests/test_phase7.py` (31 tests, plus the earlier connector tests) covers the "done when" items:

- **Recorded and mocked providers:** recorded Google and Graph JSON in `tests/fixtures/` (paging included), and a moto account with public and private buckets and encrypted and unencrypted, public and private RDS instances.
- **Pass to fail:** a pass that turns into a fail creates an open Task and a `check_failed` Alert.
- **Credential secrecy:** credentials appear in no API response, stored error, log record or alert.
- **Also covered:**
  - retries: exhausted, and recovered;
  - schedule selection;
  - roles: admin and engineer manage; DPO and auditor read only (writes give 403); employee gets 403;
  - cross-tenant access gives 404;
  - validation;
  - disable and re-enable.

Frontend: `src/views/__tests__/phase7.test.tsx` (add, run, JSON check, read-only roles, 403, axe).

## Not done or limits

- Google OAuth by an admin (instead of a service account) is not offered.
- Website scans are not yet on the daily schedule; only connectors are.
- `/readyz` does not check Redis yet.
- The sample connectors (`identity.py`, `cloud.py`, `device.py`) remain for `run_checks` and the demo seed (Phase 9).
- The Microsoft registration report needs Entra ID P1. Without it, users show MFA as unknown (`needs_evidence`).
