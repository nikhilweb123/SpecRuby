#!/usr/bin/env bash
# Back up the database and the encrypted files. Run from the repository root:  bash deploy/backup.sh
# deploy/.env is NOT included: keep a separate copy of it, away from these backups.
# Restoring has not been rehearsed yet: do a trial restore before relying on these files.
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE="sudo docker compose -f deploy/docker-compose.deploy.yml --env-file deploy/.env"
OUT="${BACKUP_DIR:-$HOME/specruby-backups}"
STAMP=$(date +%Y%m%d-%H%M%S)
mkdir -p "$OUT"
chmod 700 "$OUT"
umask 077
$COMPOSE exec -T db pg_dump -U specruby -d specruby --clean --if-exists | gzip > "$OUT/db-$STAMP.sql.gz"
$COMPOSE exec -T api tar -C /data -czf - storage > "$OUT/files-$STAMP.tar.gz"
gzip -t "$OUT/db-$STAMP.sql.gz"
gzip -t "$OUT/files-$STAMP.tar.gz"
ls -lh "$OUT"/*"$STAMP"*
echo "Copy these off the server."
