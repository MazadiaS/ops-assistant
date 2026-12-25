#!/bin/sh
# Puts back what infra/backup.sh has saved:  infra/restore.sh backups/2026-12-23_15-50-36
#
# Also on a new server: with the same SECRET_KEY in .env, or everybody has to sign in
# again and the secrets of workflow steps have to be entered again.
set -eu
folder=$(cd "${1:?Which backup? For example: infra/restore.sh backups/2026-12-23_15-50-36}" && pwd)
cd "$(dirname "$0")/.."
for file in database.dump uploads.tar; do
  [ -s "$folder/$file" ] || { echo "$folder/$file is missing. Nothing was changed." >&2; exit 1; }
done
printf 'This replaces the database and all uploaded files with the backup.\nType "restore" to go on: '
read -r answer
[ "$answer" = restore ] || { echo "Nothing was changed."; exit 1; }

docker compose --profile app stop backend worker
docker compose up -d --wait db redis
# First into a new database. If something is wrong with the backup, the old one is still there.
docker compose exec -T db sh -eu -c '
  dropdb -U "$POSTGRES_USER" --if-exists restoring
  createdb -U "$POSTGRES_USER" restoring
  pg_restore -U "$POSTGRES_USER" -d restoring --exit-on-error' < "$folder/database.dump"
docker compose exec -T db sh -eu -c '
  dropdb -U "$POSTGRES_USER" --force "$POSTGRES_DB"
  psql -U "$POSTGRES_USER" -d postgres -qc "ALTER DATABASE restoring RENAME TO \"$POSTGRES_DB\""'
# Jobs that belong to the old database. Whatever is still to be done is queued again by itself.
docker compose exec -T redis redis-cli flushall > /dev/null
docker compose run --rm --no-deps -T --entrypoint sh backend -eu -c '
  find /data/uploads -mindepth 1 -delete
  tar -C /data/uploads -xf -' < "$folder/uploads.tar"
# This also brings the database of an older version up to date.
docker compose --profile app up -d --wait
echo "Restored."
