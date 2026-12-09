#!/usr/bin/env bash
# Install the JULI menu entry and its icon for the current user (no sudo).
# The icon is the J mark without a background: assets/icons/juli.svg and the
# transparent PNGs in assets/icons/png (made by deploy/desktop/render_icons.py).
# They are copied into the user's hicolor icon theme as "juli"; the entry uses
# Icon=juli. Running this script again refreshes the icon.
set -euo pipefail
project="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
applications="$data/applications"
icons="$data/icons/hicolor"
target="$applications/juli.desktop"

[ -x "$project/.venv/bin/python" ] || { echo "error: $project/.venv is missing" >&2; exit 1; }
"$project/.venv/bin/python" -c "import webview, PySide6" 2>/dev/null \
  || { echo "error: install requirements-desktop.txt into .venv first" >&2; exit 1; }

for size in 16 24 32 48 64 128 256 512; do
  png="$project/assets/icons/png/juli-$size.png"
  [ -f "$png" ] || { echo "error: $png is missing (run deploy/desktop/render_icons.py)" >&2; exit 1; }
  install -D -m 644 "$png" "$icons/${size}x${size}/apps/juli.png"
done
install -D -m 644 "$project/assets/icons/juli-icon.svg" "$icons/scalable/apps/juli.svg"  # tight viewBox
if command -v gtk-update-icon-cache >/dev/null; then
  gtk-update-icon-cache -f -t -q "$icons" || true
fi

mkdir -p "$applications"
sed "s|@PROJECT@|$project|g" "$project/deploy/desktop/juli.desktop.in" > "$target"
chmod 644 "$target"
if command -v desktop-file-validate >/dev/null; then desktop-file-validate "$target"; fi
if command -v update-desktop-database >/dev/null; then update-desktop-database "$applications"; fi
echo "Installed $target"
echo "Icon: juli (in $icons)"
