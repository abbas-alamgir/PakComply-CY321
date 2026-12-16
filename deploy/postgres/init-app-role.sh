#!/usr/bin/env bash
# Creates the role PakComply connects as, and its database.
#
# Row-level security does not apply to superusers or to roles with BYPASSRLS,
# so the application must never connect as the postgres superuser. This role
# owns its tables (FORCE ROW LEVEL SECURITY makes policies apply to the owner
# too) and may create databases only so the test runner can make test_<name>.
#
# Runs automatically from /docker-entrypoint-initdb.d in docker-compose, and
# from CI with PGHOST/PGPASSWORD pointing at the database service.
#
# Environment:
#   POSTGRES_USER          superuser to connect as (set by the postgres image)
#   PAKCOMPLY_DB_USER      application role       (default: pakcomply)
#   PAKCOMPLY_DB_NAME      application database   (default: pakcomply)
#   PAKCOMPLY_DB_PASSWORD  application password   (required)
set -euo pipefail

: "${PAKCOMPLY_DB_PASSWORD:?Set PAKCOMPLY_DB_PASSWORD}"
APP_USER="${PAKCOMPLY_DB_USER:-pakcomply}"
APP_DB="${PAKCOMPLY_DB_NAME:-pakcomply}"

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres \
  -v app_user="$APP_USER" -v app_db="$APP_DB" -v app_password="$PAKCOMPLY_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEROLE CREATEDB PASSWORD %L',
              :'app_user', :'app_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user')
\gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'app_db', :'app_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'app_db')
\gexec
SQL
echo "Created role '$APP_USER' (NOSUPERUSER NOBYPASSRLS) and database '$APP_DB'."
