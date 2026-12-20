#!/usr/bin/env bash
# Build dist/reclaim_<version>_all.deb. No root needed.
#   packaging/build-deb.sh
# Install it with a double-click (App Center), or: sudo apt install ./dist/reclaim_<version>_all.deb
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
version="$(/usr/bin/python3 -c "import sys; sys.path.insert(0, '$src'); import reclaim; print(reclaim.__version__)")"
root="$src/dist/build/reclaim_${version}_all"
out="$src/dist/reclaim_${version}_all.deb"
rm -rf "$root" && mkdir -p "$root/DEBIAN"

# app: /usr/lib/reclaim/{reclaim,bin}, launcher on PATH
install -d "$root/usr/lib/reclaim/bin" "$root/usr/bin"
cp -r "$src/reclaim" "$root/usr/lib/reclaim/"
install -m755 "$src/bin/reclaim" "$root/usr/lib/reclaim/bin/reclaim"
find "$root/usr/lib/reclaim" \( -name __pycache__ -o -name '*.pyc' \) -prune -exec rm -rf {} +
ln -s ../lib/reclaim/bin/reclaim "$root/usr/bin/reclaim"
# root helper + polkit action (a clear password prompt)
install -Dm755 "$src/packaging/reclaim-helper" "$root/usr/libexec/reclaim/reclaim-helper"
install -Dm644 "$src/data/io.github.reclaim.helper.policy" "$root/usr/share/polkit-1/actions/io.github.reclaim.helper.policy"
# desktop integration
install -Dm644 "$src/data/io.github.reclaim.Reclaim.desktop" "$root/usr/share/applications/io.github.reclaim.Reclaim.desktop"
install -Dm644 "$src/data/io.github.reclaim.Reclaim.svg" "$root/usr/share/icons/hicolor/scalable/apps/io.github.reclaim.Reclaim.svg"
install -Dm644 "$src/data/io.github.reclaim.Reclaim.metainfo.xml" "$root/usr/share/metainfo/io.github.reclaim.Reclaim.metainfo.xml"
# docs
install -Dm644 "$src/README.md" "$root/usr/share/doc/reclaim/README.md"
{ echo "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/"
  echo "Upstream-Name: reclaim"; echo "Source: https://github.com/viralvaghela/reclaim"; echo
  echo "Files: *"; echo "Copyright: 2026 Viral Vaghela and Reclaim contributors"; echo "License: MIT"
  sed 's/^/ /; s/^ $/ ./' "$src/LICENSE"; } > "$root/usr/share/doc/reclaim/copyright"
chmod -R u=rwX,go=rX "$root/usr"; chmod 755 "$root" "$root/DEBIAN"
chmod 755 "$root/usr/lib/reclaim/bin/reclaim" "$root/usr/libexec/reclaim/reclaim-helper"

size="$(du -sk "$root/usr" | cut -f1)"
cat > "$root/DEBIAN/control" <<CTRL
Package: reclaim
Version: $version
Section: utils
Priority: optional
Architecture: all
Maintainer: Viral Vaghela <viralvaghela@users.noreply.github.com>
Installed-Size: $size
Depends: python3 (>= 3.10), python3-gi, gir1.2-glib-2.0, gir1.2-gdkpixbuf-2.0, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-webkit-6.0, pkexec | policykit-1
Recommends: libnotify-bin
Suggests: docker.io, flatpak
Homepage: https://github.com/viralvaghela/reclaim
Description: Find and safely clean disk junk on Ubuntu
 Reclaim finds what fills your disk: old snap versions, old kernels, logs,
 browser and app caches, developer caches, forgotten node_modules and
 virtualenvs, Docker leftovers and Android emulators. Every item says what it
 is, why it's safe and how to get it back; only safe items are pre-selected.
 .
 Also: duplicates, similar photos, empty folders and broken links, an app
 uninstaller (snap, Flatpak, apt, AppImage) and a startup apps manager.
CTRL
cat > "$root/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
  command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
  command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
fi
POST
cat > "$root/DEBIAN/postrm" <<'POST'
#!/bin/sh
set -e
if [ "$1" = remove ] || [ "$1" = purge ]; then
  command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
  command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
fi
POST
chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/postrm"

dpkg-deb --root-owner-group -Zxz --build "$root" "$out" >/dev/null
rm -rf "$src/dist/build"
echo "Built $out ($(du -h "$out" | cut -f1))"
