# Backup and restore runbook

Targets: lose at most 24 hours of data (RPO) and restore within 4 hours (RTO).

## Backup
- Cron on the host: `0 2 * * * cd /opt/pakcomply && sh deploy/scripts/backup.sh`
- Dumps go to `./backups`, kept 30 days. Copy them off the host (object storage with versioning).
- Evidence files live in the `media` volume (or S3 with object lock); back that up with the same schedule.

## Restore
1. Stop the app: `docker compose -f docker-compose.prod.yml stop backend worker nginx`
2. `docker compose -f docker-compose.prod.yml exec -T db dropdb -U postgres pakcomply`
3. `docker compose -f docker-compose.prod.yml exec -T db createdb -U postgres -O pakcomply pakcomply`
4. `docker compose -f docker-compose.prod.yml exec -T db pg_restore -U postgres -d pakcomply < backups/<file>.dump`
5. Start again: `docker compose -f docker-compose.prod.yml up -d`, then check `/readyz` and sign in.

## Drill
`deploy/scripts/restore_drill.sh` dumps the database, restores it into a scratch database and compares
row counts of the main tables. CI runs it on every pull request after seeding the demo organisation.
Run it by hand before each release:
`PSQL_EXEC="docker compose -f docker-compose.prod.yml exec -T db" sh deploy/scripts/restore_drill.sh`
