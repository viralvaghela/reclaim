#!/usr/bin/env bash
# Install Reclaim for the current user: ~/.local/share/reclaim + ~/.local/bin/reclaim + app menu entry.
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
dest="$HOME/.local/share/reclaim"
rm -rf "$dest"
mkdir -p "$dest" "$HOME/.local/bin" "$HOME/.local/share/applications"
cp -r "$src/reclaim" "$src/bin" "$dest/"
find "$dest" -name __pycache__ -prune -exec rm -rf {} +
ln -sf "$dest/bin/reclaim" "$HOME/.local/bin/reclaim"
cp "$src/data/io.github.reclaim.Reclaim.desktop" "$HOME/.local/share/applications/"
install -Dm644 "$src/data/io.github.reclaim.Reclaim.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/io.github.reclaim.Reclaim.svg"
echo "Installed. Run 'reclaim' or open Reclaim from the app menu."
