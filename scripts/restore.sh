#!/bin/sh
# Restore a backup made by backup.sh. THIS REPLACES ALL CURRENT DATA.
#   ./scripts/restore.sh backups/db-<ts>.dump backups/storage-<ts>.tar.gz
# Run from the project folder with the stack up. The .env must hold the SAME ENCRYPTION_KEY and FINGERPRINT_KEY
# as when the backup was made.
set -eu
DB_DUMP=${1:?db dump file}
STORAGE=${2:?storage archive}
printf 'This replaces the database and all uploaded files with the backup. Type RESTORE to continue: '
read -r answer
[ "$answer" = "RESTORE" ] || { echo "cancelled"; exit 1; }
docker compose stop backend worker frontend
docker compose exec -T db sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$DB_DUMP"
docker compose run --rm --no-deps -v "$(pwd)/$(dirname "$STORAGE"):/restore:ro" --entrypoint sh worker \
  -c "rm -rf /data/storage/* && tar -xzf /restore/$(basename "$STORAGE") -C /data"
docker compose up -d
echo "restored; the backend applies any newer migrations on start"
