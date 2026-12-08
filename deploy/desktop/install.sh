#!/usr/bin/env bash
# Install the JULI menu entry for the current user (no sudo).
# The entry points at assets/icons/juli.svg in this repository: replacing that
# one file changes the icon (the menu picks it up after the next login or after
# running this script again).
set -euo pipefail
project="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
applications="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
target="$applications/juli.desktop"

[ -x "$project/.venv/bin/python" ] || { echo "error: $project/.venv is missing" >&2; exit 1; }
"$project/.venv/bin/python" -c "import webview, PySide6" 2>/dev/null \
  || { echo "error: install requirements-desktop.txt into .venv first" >&2; exit 1; }

mkdir -p "$applications"
sed "s|@PROJECT@|$project|g" "$project/deploy/desktop/juli.desktop.in" > "$target"
chmod 644 "$target"
if command -v desktop-file-validate >/dev/null; then desktop-file-validate "$target"; fi
if command -v update-desktop-database >/dev/null; then update-desktop-database "$applications"; fi
echo "Installed $target"
echo "Icon: $project/assets/icons/juli.svg"
