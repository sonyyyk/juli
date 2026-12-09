#!/usr/bin/env bash
# Remove the JULI menu entry and its icon of the current user.
set -euo pipefail
data="${XDG_DATA_HOME:-$HOME/.local/share}"
applications="$data/applications"
icons="$data/icons/hicolor"
rm -f "$applications/juli.desktop"
for size in 16 24 32 48 64 128 256 512; do rm -f "$icons/${size}x${size}/apps/juli.png"; done
rm -f "$icons/scalable/apps/juli.svg"
if [ -d "$icons" ] && command -v gtk-update-icon-cache >/dev/null; then
  gtk-update-icon-cache -f -t -q "$icons" || true
fi
if command -v update-desktop-database >/dev/null; then update-desktop-database "$applications"; fi
echo "Removed $applications/juli.desktop and the juli icon"
