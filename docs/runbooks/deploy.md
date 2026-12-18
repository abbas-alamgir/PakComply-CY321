# Deploy runbook (Docker + nginx)

1. On a Linux host with Docker, clone the repository into `/opt/pakcomply`.
2. `cp deploy/prod.env.example deploy/prod.env` and fill every value. Generate keys with:
   - secret key: `python -c "import secrets; print(secrets.token_urlsafe(50))"`
   - Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
3. Put the TLS certificate in `deploy/nginx/certs/fullchain.pem` and `privkey.pem`
   (Let's Encrypt, or for a lab: `openssl req -x509 -nodes -days 365 -newkey rsa:2048 -keyout privkey.pem -out fullchain.pem -subj "/CN=localhost"`).
4. `docker compose -f docker-compose.prod.yml up -d --build`. The `migrate` service runs
   migrations and loads the rulebook, then the API, worker and nginx start.
5. Check `https://<host>/healthz` and `/readyz`.
6. Demo only: `docker compose -f docker-compose.prod.yml exec backend python manage.py seed_demo --force`.
7. Schedule the daily backup (`backup_restore.md`).

Upgrade: `git pull && docker compose -f docker-compose.prod.yml up -d --build`.
