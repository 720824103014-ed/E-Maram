#!/usr/bin/env bash
set -euo pipefail

STAMP="$(date +%Y%m%d-%H%M%S)"
TARGET_DIR="${1:-backups}/$STAMP"
mkdir -p "$TARGET_DIR"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

PG_USER="${POSTGRES_USER:-postgres}"
PG_DB="${POSTGRES_DB:-emaram}"

echo "Backing up PostGIS database ($PG_DB) to $TARGET_DIR/db.dump..."
docker compose exec -T db pg_dump -U "$PG_USER" -d "$PG_DB" -Fc > "$TARGET_DIR/db.dump"

echo "Backing up private media volume to $TARGET_DIR/media.tar.gz..."
docker compose exec -T backend tar -czf - -C /app media > "$TARGET_DIR/media.tar.gz"

echo "Backup complete: $TARGET_DIR"
