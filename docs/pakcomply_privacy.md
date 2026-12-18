# PakComply's own privacy notice and ROPA

PakComply processes some personal data itself, so it follows the same Bill it checks.

## Privacy notice (short form, linked from the sign-in page)

**Who we are.** PakComply, operated by the organisation that hosts this installation.
**What we collect.** Your name, work email, role, sign-in times, IP address of sign-ins, and,
if your organisation installs the agent, your device name and its security settings.
**Why.** To let your organisation run its data protection compliance programme (contract with
your employer) and to keep the service secure (legitimate interest).
**Where it is kept.** On servers in Pakistan. If a non-Pakistan region is ever used, the s.31
transfer basis is recorded in the ROPA below before the move.
**How long.** Account data while your organisation uses PakComply, then deleted within 30 days
of the organisation's deletion request. Evidence is kept until its retention date. Audit logs: 1 year.
**Who sees it.** Your organisation's PakComply users and auditors it invites. No selling, no ads.
**Your rights.** Ask your organisation's DPO for access, correction or erasure. You can also complain to them.
Giving your work email is mandatory to have an account; without it you cannot sign in.

## Record of processing activities

| Activity | Data | Subjects | Basis | Retention | Location |
|---|---|---|---|---|---|
| User accounts and sign-in | name, email, role, password hash, MFA secret (encrypted) | customer staff | contract | life of tenant + 30 days | Pakistan |
| Audit log | user ID, action, IP, user agent | customer staff | legitimate interest (security) | 1 year | Pakistan |
| Device agent | hostname, OS, security settings, optional email | customer staff | contract | life of device enrolment | Pakistan |
| Identity connector results | account email, MFA on/off, admin flag, last sign-in | customer staff | contract | latest state + snapshots | Pakistan |

Tenant export (JSON + CSV) and tenant deletion are built in (Portals page, Phase 8).
