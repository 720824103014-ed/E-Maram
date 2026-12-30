#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${1:?Usage: ./scripts/restore.sh <backup_dir>}"
DB_DUMP="$BACKUP_DIR/db.dump"
MEDIA_TAR="$BACKUP_DIR/media.tar.gz"

if [ ! -f "$DB_DUMP" ]; then
  echo "Missing $DB_DUMP" >&2
  exit 1
fi

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

PG_USER="${POSTGRES_USER:-postgres}"
PG_DB="${POSTGRES_DB:-emaram}"

echo "Restoring PostGIS database ($PG_DB) from $DB_DUMP..."
docker compose exec -T db pg_restore --clean --if-exists --no-owner -U "$PG_USER" -d "$PG_DB" < "$DB_DUMP"

if [ -f "$MEDIA_TAR" ]; then
  echo "Restoring media volume from $MEDIA_TAR..."
  docker compose exec -T backend tar -xzf - -C /app < "$MEDIA_TAR"
fi

echo "Restore complete from $BACKUP_DIR"
