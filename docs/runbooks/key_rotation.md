# Encryption key rotation runbook

Connector credentials and MFA secrets are encrypted with MultiFernet (`FERNET_KEYS`).

1. Generate a new key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
2. Put it **first** in `FERNET_KEYS` (comma-separated), keep the old key after it. Restart backend and worker.
3. Re-encrypt everything with the new key: `python manage.py rotate_fernet_keys`
4. When it reports success, remove the old key from `FERNET_KEYS` and restart again.
5. Record the rotation date in the change log.
