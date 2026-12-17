#!/bin/sh
# Backup of the database and the uploaded files.
#   sh backup.sh once   one backup now
#   sh backup.sh loop   every BACKUP_INTERVAL_HOURS (default 24), deleting backups older than BACKUP_KEEP_DAYS (default 14)
# Needs PGHOST/PGUSER/PGPASSWORD/PGDATABASE; reads files from /data/storage and writes to /backups.
# Each backup is written to a temporary name first, so a half-written file is never mistaken for a good one.
set -eu
OUT=/backups
mkdir -p "$OUT"

backup_once() {
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  pg_dump -Fc -f "$OUT/.db-$ts.dump.part"
  pg_restore --list "$OUT/.db-$ts.dump.part" > /dev/null   # the dump must be readable
  mv "$OUT/.db-$ts.dump.part" "$OUT/db-$ts.dump"
  tar -czf "$OUT/.storage-$ts.tar.gz.part" -C /data storage
  mv "$OUT/.storage-$ts.tar.gz.part" "$OUT/storage-$ts.tar.gz"
  echo "$(date -u +%FT%TZ) backup ok: db-$ts.dump storage-$ts.tar.gz"
}

prune() {
  find "$OUT" -maxdepth 1 \( -name 'db-*.dump' -o -name 'storage-*.tar.gz' \) -mtime +"${BACKUP_KEEP_DAYS:-14}" -print -delete
  find "$OUT" -maxdepth 1 -name '.*.part' -mmin +720 -delete
}

case "${1:-once}" in
  once) backup_once ;;
  loop)
    while true; do
      if backup_once; then prune; else echo "$(date -u +%FT%TZ) BACKUP FAILED" >&2; fi
      sleep $(( ${BACKUP_INTERVAL_HOURS:-24} * 3600 ))
    done ;;
  *) echo "usage: backup.sh once|loop" >&2; exit 2 ;;
esac
