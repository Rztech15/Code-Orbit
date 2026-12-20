#!/usr/bin/env sh
# Restores a backup into the running database. This REPLACES all current data.
# Usage:  sh ops/restore.sh backups/codeorbit-20261219-120000.sql.gz
set -eu
[ $# -eq 1 ] || { echo "Usage: sh ops/restore.sh <backup.sql.gz>" >&2; exit 1; }
printf "This replaces ALL data in the database. Type yes to continue: "
read answer
[ "$answer" = "yes" ] || { echo "Cancelled."; exit 1; }
docker compose exec -T db psql -U codeorbit -d postgres -c "DROP DATABASE IF EXISTS codeorbit WITH (FORCE)" -c "CREATE DATABASE codeorbit OWNER codeorbit"
gunzip -c "$1" | docker compose exec -T db psql -U codeorbit -d codeorbit -v ON_ERROR_STOP=1 -q
echo "Restored from $1"
