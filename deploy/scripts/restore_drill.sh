#!/usr/bin/env sh
# Backup-and-restore drill: dump the live database, restore it into a scratch
# database, and check that row counts match. Exit code 0 means the drill passed.
#   PSQL_EXEC="docker compose -f docker-compose.prod.yml exec -T db" sh deploy/scripts/restore_drill.sh
# PSQL_EXEC is the command prefix that runs PostgreSQL tools as the superuser.
set -eu
EXEC=${PSQL_EXEC:?set PSQL_EXEC}
SRC=${SRC_DB:-pakcomply}
DST=${SRC}_restore_drill
TABLES="tenancy_tenant tenancy_user tenancy_auditlog compliance_finding compliance_testresult evidence_evidence privacy_ops_breach inventory_processingactivity"

counts() {
  for t in $TABLES; do
    printf '%s=' "$t"; $EXEC psql -U postgres -d "$1" -tAc "select count(*) from $t"
  done
}

start=$(date +%s)
$EXEC pg_dump -U postgres -Fc "$SRC" > /tmp/drill.dump
$EXEC dropdb -U postgres --if-exists "$DST"
$EXEC createdb -U postgres "$DST"
$EXEC pg_restore -U postgres -d "$DST" < /tmp/drill.dump
counts "$SRC" > /tmp/drill.src
counts "$DST" > /tmp/drill.dst
$EXEC dropdb -U postgres "$DST"
cat /tmp/drill.dst
if diff -u /tmp/drill.src /tmp/drill.dst; then
  echo "RESTORE DRILL PASSED in $(( $(date +%s) - start )) s"
else
  echo "RESTORE DRILL FAILED: row counts differ"; exit 1
fi
