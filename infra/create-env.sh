#!/bin/sh
# Writes .env with random passwords:  infra/create-env.sh
set -eu
umask 077
cd "$(dirname "$0")/.."
if [ -e .env ]; then
  echo ".env exists already. Nothing was changed." >&2
  exit 1
fi
random() { LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$1"; }
owner=$(random 32)
app=$(random 32)
redis=$(random 32)
# Line by line in the shell itself: everybody on this machine can see what other programs are started with.
while IFS= read -r line; do
  case $line in
    SECRET_KEY=) line=$line$(random 64) ;;
    DEMO_PASSWORD=) line=$line$(random 14) ;;
    POSTGRES_PASSWORD=) line=$line$owner ;;
    APP_DB_PASSWORD=) line=$line$app ;;
    REDIS_PASSWORD=) line=$line$redis ;;
    *:POSTGRES_PASSWORD@*) line=${line%%:POSTGRES_PASSWORD@*}:$owner@${line#*:POSTGRES_PASSWORD@} ;;
    *:APP_DB_PASSWORD@*) line=${line%%:APP_DB_PASSWORD@*}:$app@${line#*:APP_DB_PASSWORD@} ;;
    *:REDIS_PASSWORD@*) line=${line%%:REDIS_PASSWORD@*}:$redis@${line#*:REDIS_PASSWORD@} ;;
  esac
  printf '%s\n' "$line"
done < .env.example > .env
echo "Wrote .env. For answers from a real model, add ANTHROPIC_API_KEY or OPENAI_API_KEY to it."
