#!/bin/sh
# Install the latest Reclaim release on Ubuntu 24.04+:
#   curl -fsSL https://raw.githubusercontent.com/viralvaghela/reclaim/main/install.sh | sh
set -eu
repo="viralvaghela/reclaim"
url="$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest" | grep -o "https://[^\"]*_all\.deb" | head -n1)"
[ -n "$url" ] || { echo "Couldn't find a .deb in the latest release of $repo." >&2; exit 1; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
chmod 755 "$tmp"
echo "Downloading $(basename "$url")…"
curl -fsSL -o "$tmp/reclaim.deb" "$url"
chmod 644 "$tmp/reclaim.deb"
echo "Installing (you'll be asked for your password)…"
sudo apt-get install -y "$tmp/reclaim.deb"
echo "Done. Open Reclaim from your app menu, or run: reclaim"
