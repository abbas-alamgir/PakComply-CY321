#!/usr/bin/env sh
# Daily PostgreSQL backup (BUILD_SPEC 13.8). Run from cron on the Docker host:
#   0 2 * * *  cd /opt/pakcomply && sh deploy/scripts/backup.sh
# Keeps 30 days of custom-format dumps in ./backups.
set -eu
COMPOSE="docker compose -f docker-compose.prod.yml"
STAMP=$(date +%Y%m%d-%H%M%S)
$COMPOSE exec -T db pg_dump -U postgres -Fc pakcomply > "backups/pakcomply-$STAMP.dump"
find backups -name 'pakcomply-*.dump' -mtime +30 -delete
echo "backup written: backups/pakcomply-$STAMP.dump"
