#!/usr/bin/env bash
# Open the JULI window of THIS checkout on a separate demo database, so a branch can be
# tested before it is merged. The real database and its key are not used:
#   ~/juli-demo/<branch>/juli.db   (plaintext, demo records and live system readings only)
# While the window is open, a Collector writes to the demo database every 10 s; both stop
# when the window closes. Nothing is deleted: the demo database stays for the next start.
set -euo pipefail
project="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project"
python="$project/.venv/bin/python"
[ -x "$python" ] || { echo "error: $project/.venv is missing" >&2; exit 1; }
branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null | tr '/' '-')"
folder="${JULI_DEMO_DIR:-$HOME/juli-demo/${branch:-demo}}"
export JULI_DB_PATH="$folder/juli.db" JULI_DB_ENCRYPTION=off
echo "Demo database: $JULI_DB_PATH (the real one is not used)"
"$python" deploy/demo/fill.py
"$python" main.py collect --interval 10 >/dev/null 2>&1 &
collector=$!
trap 'kill "$collector" 2>/dev/null || true' EXIT
"$python" -m app.desktop
