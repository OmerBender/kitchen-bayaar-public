#!/usr/bin/env bash
# Restore a backup made by backup.sh. STOPS the app while restoring.
#   ./deploy/restore.sh backups/db-YYYYmmdd-HHMMSS.dump backups/storage-YYYYmmdd-HHMMSS.tar.gz
set -euo pipefail
cd "$(dirname "$0")/.."
DB_DUMP="${1:?db dump path}"; STORAGE_TGZ="${2:?storage archive path}"
set -a; source .env; set +a
COMPOSE="docker compose -f docker-compose.prod.yml"

$COMPOSE stop app caddy
$COMPOSE exec -T db psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE);" -c "CREATE DATABASE \"$POSTGRES_DB\";"
$COMPOSE exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner < "$DB_DUMP"
$COMPOSE run --rm --no-deps -T --entrypoint "sh -c 'rm -rf /data/storage/* && tar -xzf - -C /data'" app < "$STORAGE_TGZ"
$COMPOSE up -d
echo "restore complete"
