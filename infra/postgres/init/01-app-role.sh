#!/bin/sh
# Runs once, when the database volume is first created.
#
# The API and worker connect as this role. It owns nothing and cannot bypass
# row-level security, so people only get what their teams may see, even if a query
# forgets to filter. Migrations use the owner account instead.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_user APP_DB_USER
\getenv app_password APP_DB_PASSWORD
\getenv db POSTGRES_DB
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT CONNECT ON DATABASE :"db" TO :"app_user";
SQL
