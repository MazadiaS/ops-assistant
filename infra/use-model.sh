#!/bin/sh
# Decides which model answers on this server:
#
#   infra/use-model.sh deepseek      or: anthropic, openai, and demo for the script without a real model
#
# Asks for the API key and writes it to .env. The key appears neither on the screen nor in the history
# of the shell. Then the assistant restarts what has to know it, which takes a few seconds.
set -eu
umask 077
cd "$(dirname "$0")/.."

key='' model='' address=''
case "${1:-}" in
  deepseek) provider=openai key=OPENAI_API_KEY model=deepseek-flash address=https://api.deepseek.com ;;
  openai) provider=openai key=OPENAI_API_KEY model=$(sed -n 's/^OPENAI_MODEL=//p' .env.example) ;;
  anthropic) provider=anthropic key=ANTHROPIC_API_KEY ;;
  demo) provider=demo ;;
  *)
    sed -n '2,7s/^# \{0,1\}//p' "$0" >&2
    exit 1
    ;;
esac

# Replaces a line of .env, or adds it. The value is not an argument, because others could see those.
put() {
  value=$2 awk -v name="$1" '
    index($0, name "=") == 1 { if (!done) print name "=" ENVIRON["value"]; done = 1; next }
    { print }
    END { if (!done) print name "=" ENVIRON["value"] }
  ' .env > .env.new
  mv .env.new .env
}

if [ -n "$key" ]; then
  if [ -t 0 ]; then
    trap 'stty echo' EXIT
    trap 'echo; exit 130' INT TERM
    stty -echo
    printf 'Paste the API key (it stays invisible) and press Enter: '
  fi
  # A key from a file may come without a line break. For the shell, that is a failure.
  IFS= read -r secret || true
  [ -t 0 ] && { stty echo; trap - EXIT INT TERM; echo; }
  secret=$(printf %s "$secret" | tr -d '[:space:]')
  [ -n "$secret" ] || { echo "No key, so nothing was changed." >&2; exit 1; }
  put "$key" "$secret"
fi
if [ "$provider" = openai ]; then
  put OPENAI_MODEL "$model"
  put OPENAI_BASE_URL "$address"
fi
put LLM_PROVIDER "$provider"

docker compose up -d --wait
echo "Done. The answers now come from: $1"
