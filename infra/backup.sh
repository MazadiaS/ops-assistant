#!/bin/sh
# Saves the database and the uploaded files:  infra/backup.sh [folder]
#
# Run it every day with cron, and copy the result to another machine. The README says how to
# restore it. SECRET_KEY from .env is not part of it: keep a copy of that somewhere safe too.
set -eu
umask 077
cd "$(dirname "$0")/.."
folder="${1:-backups}/$(date +%Y-%m-%d_%H-%M-%S)"
mkdir -p "$folder"
# The database first: then every file it knows about is already there.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$folder/database.dump"
docker compose exec -T backend tar -C /data/uploads -cf - . > "$folder/uploads.tar"
echo "$folder"
