#!/usr/bin/env bash
# Remove the JULI menu entry of the current user.
set -euo pipefail
applications="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
rm -f "$applications/juli.desktop"
if command -v update-desktop-database >/dev/null; then update-desktop-database "$applications"; fi
echo "Removed $applications/juli.desktop"
