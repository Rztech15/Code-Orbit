#!/usr/bin/env sh
# Writes a compressed copy of the database next to this script's folder: backups/codeorbit-YYYYMMDD-HHMMSS.sql.gz
# Run it from the project folder:  sh ops/backup.sh
set -eu
mkdir -p backups
file="backups/codeorbit-$(date +%Y%m%d-%H%M%S).sql.gz"
docker compose exec -T db pg_dump -U codeorbit -d codeorbit --no-owner | gzip > "$file"
test -s "$file" || { echo "Backup is empty. Is the database running?" >&2; rm -f "$file"; exit 1; }
echo "Saved $file"
# Keep the 14 newest backups.
ls -1t backups/codeorbit-*.sql.gz | tail -n +15 | xargs -r rm --
