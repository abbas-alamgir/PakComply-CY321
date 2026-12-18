# Incident response runbook (PakComply's own breaches)

1. Record the incident in PakComply's own tenant (Breaches page). The 72-hour clock starts at "aware".
2. Contain: rotate affected keys (`key_rotation.md`), revoke sessions (password reset), revoke agent tokens.
3. Check the audit log for the actor, time and objects involved.
4. Draft the Commission notice from the breach page; the DPO approves it; send before hour 72.
5. Tell affected customers. Close the breach with the measures taken.
