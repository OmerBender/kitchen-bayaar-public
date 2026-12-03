#!/usr/bin/env bash
# Nightly backup: PostgreSQL dump + the private storage volume (signatures, PDFs).
#   ./deploy/backup.sh [/path/to/backups]      (run from the repository root on the server)
# Keeps the last 30 days. Copy the backup directory off the machine (rclone / S3 / NAS).
set -euo pipefail
# Backups contain password hashes, signatures and delivery documents: owner-only files.
umask 077
cd "$(dirname "$0")/.."
DEST="${1:-./backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DEST"
set -a; source .env; set +a

docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --format=custom \
  > "$DEST/db-$STAMP.dump"

docker compose -f docker-compose.prod.yml run --rm --no-deps -T \
  --entrypoint "tar -czf - -C /data storage" app \
  > "$DEST/storage-$STAMP.tar.gz"

find "$DEST" -name 'db-*.dump' -mtime +30 -delete
find "$DEST" -name 'storage-*.tar.gz' -mtime +30 -delete
echo "backup written: $DEST/db-$STAMP.dump  $DEST/storage-$STAMP.tar.gz"
