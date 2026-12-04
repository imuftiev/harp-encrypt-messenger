#!/bin/sh
set -eu
cd "$(dirname "$0")"

if [ ! -f .env ]; then
    umask 077
    python3 - <<'PY'
from pathlib import Path
from secrets import token_hex, token_urlsafe

with Path(".env").open("x") as config:
    config.write("POSTGRES_PASSWORD=" + token_urlsafe(24) + "\n")
    config.write("SECRET_KEY=" + token_hex(32) + "\n")
PY
fi

exec docker compose up --build --wait "$@"
