#!/usr/bin/env python3
"""Create a fake home folder full of junk for testing Reclaim.

  testdata/backup/  pristine copy, never cleaned (the master)
  testdata/main/    working copy: point Reclaim at this and clean it

After a clean, restore main from backup with scripts/reset_testdata.sh
instead of regenerating. Re-run this script only to change the data
(it refuses to overwrite an existing backup unless you pass --force).
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "testdata")
MB = 1024 * 1024
DAY = 86400
NOW = time.time()


def write(path, size=0, text=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        if text is not None:
            f.write(text.encode())
        left = size
        while left > 0:  # random bytes so compressing filesystems still use real space
            chunk = min(left, 4 * MB)
            f.write(os.urandom(chunk))
            left -= chunk


def blob_dir(path, total_mb, files=4):
    for n in range(files):
        write(os.path.join(path, f"part{n}.bin"), total_mb * MB // files)


def age(path, days):
    """Set mtime of path and everything under it to `days` ago (deepest first)."""
    t = NOW - days * DAY
    for dirpath, dirnames, filenames in os.walk(path, topdown=False):
        for n in filenames + dirnames:
            p = os.path.join(dirpath, n)
            os.utime(p, (t, t), follow_symlinks=False)
    os.utime(path, (t, t))


def build(home):
    code = os.path.join(home, "code")

    # Things that must SURVIVE any clean.
    write(os.path.join(home, "Documents", "important.txt"), text="do not delete me\n")
    write(os.path.join(home, ".ssh", "id_ed25519"), text="fake key\n")

    # Stale JS project (120 days) -> node_modules pre-selected
    p = os.path.join(code, "old-webapp")
    write(os.path.join(p, "package.json"), text='{"name": "old-webapp"}\n')
    write(os.path.join(p, "package-lock.json"), text="{}\n")
    write(os.path.join(p, "src", "index.js"), text="console.log('keep me')\n")
    blob_dir(os.path.join(p, "node_modules", "left-pad"), 12)
    age(p, 120)

    # Active JS project (today) -> listed but NOT pre-selected
    p = os.path.join(code, "active-webapp")
    write(os.path.join(p, "package.json"), text='{"name": "active-webapp"}\n')
    write(os.path.join(p, "src", "app.js"), text="// work in progress\n")
    blob_dir(os.path.join(p, "node_modules", "react"), 6)

    # Monorepo with nested node_modules, stale
    p = os.path.join(code, "monorepo")
    write(os.path.join(p, "package-lock.json"), text="{}\n")  # lockfile at the repo root
    for pkg in ("api", "web"):
        q = os.path.join(p, "packages", pkg)
        write(os.path.join(q, "package.json"), text=f'{{"name": "{pkg}"}}\n')
        blob_dir(os.path.join(q, "node_modules", "lodash"), 4)
    age(p, 200)

    # Stale Rust project -> target pre-selected
    p = os.path.join(code, "rust-tool")
    write(os.path.join(p, "Cargo.toml"), text='[package]\nname = "rust-tool"\n')
    write(os.path.join(p, "src", "main.rs"), text="fn main() {}\n")
    blob_dir(os.path.join(p, "target", "debug", "deps"), 20)
    age(p, 90)

    # A folder named target that is NOT a Rust project -> must be ignored
    write(os.path.join(home, "Pictures", "target", "photo.jpg"), 2 * MB)

    # Stale Python project with requirements.txt -> .venv pre-selected
    p = os.path.join(code, "ml-experiment")
    write(os.path.join(p, "requirements.txt"), text="numpy\n")
    write(os.path.join(p, "train.py"), text="print('hi')\n")
    write(os.path.join(p, ".venv", "pyvenv.cfg"), text="home = /usr/bin\n")
    blob_dir(os.path.join(p, ".venv", "lib", "python3.14", "site-packages"), 10)
    age(p, 60)

    # Stale venv with no requirements file -> listed, NOT pre-selected
    p = os.path.join(home, "scratch", "orphan")
    write(os.path.join(p, "env", "pyvenv.cfg"), text="home = /usr/bin\n")
    blob_dir(os.path.join(p, "env", "lib"), 5)
    age(p, 300)

    # Symlink trap: node_modules is a link to Documents -> must never be followed or deleted
    p = os.path.join(code, "trap")
    write(os.path.join(p, "package.json"), text='{"name": "trap"}\n')
    os.symlink(os.path.join(home, "Documents"), os.path.join(p, "node_modules"))

    # Installed Electron app shipping its own node_modules -> must never be listed
    p = os.path.join(home, "Downloads", "SomeEditor", "resources", "app")
    write(os.path.join(p, "package.json"), text='{"name": "some-editor"}\n')
    blob_dir(os.path.join(p, "node_modules", "electron-dep"), 3)
    age(os.path.join(home, "Downloads"), 150)

    # Stale project WITHOUT a lockfile -> listed, NOT pre-selected
    p = os.path.join(code, "no-lock")
    write(os.path.join(p, "package.json"), text='{"name": "no-lock"}\n')
    blob_dir(os.path.join(p, "node_modules", "dep"), 3)
    age(p, 100)

    # Developer caches
    blob_dir(os.path.join(home, ".cache", "pip", "http"), 8)
    blob_dir(os.path.join(home, ".cache", "uv", "wheels"), 5)
    blob_dir(os.path.join(home, ".npm", "_cacache", "content-v2"), 6)
    blob_dir(os.path.join(home, ".cargo", "registry", "cache"), 4)
    blob_dir(os.path.join(home, ".cache", "go-build", "00"), 3)
    blob_dir(os.path.join(home, ".gradle", "caches", "modules-2"), 5)
    blob_dir(os.path.join(home, ".cache", "huggingface", "hub", "models--tiny"), 15)
    # Go module cache style: read-only files and folders
    ro = os.path.join(home, ".cache", "go-build", "ro")
    write(os.path.join(ro, "readonly.bin"), 2 * MB)
    os.chmod(os.path.join(ro, "readonly.bin"), 0o444)
    os.chmod(ro, 0o555)

    # Android emulators: one stale, one recent
    avd = os.path.join(home, ".android", "avd")
    write(os.path.join(avd, "Pixel_4_API_30.ini"), text="path=...\n")
    blob_dir(os.path.join(avd, "Pixel_4_API_30.avd"), 10)
    age(os.path.join(avd, "Pixel_4_API_30.avd"), 400)
    write(os.path.join(avd, "Pixel_8_API_35.ini"), text="path=...\n")
    blob_dir(os.path.join(avd, "Pixel_8_API_35.avd"), 6)

    # Large files: an old ISO, a recent video, an AI model, an archive
    write(os.path.join(home, "Downloads", "ubuntu-22.04-desktop.iso"), 40 * MB)
    age(os.path.join(home, "Downloads", "ubuntu-22.04-desktop.iso"), 420)
    write(os.path.join(home, "Videos", "holiday-2024.mkv"), 25 * MB)
    age(os.path.join(home, "Videos", "holiday-2024.mkv"), 200)
    write(os.path.join(home, "Videos", "screen-recording.mp4"), 12 * MB)
    write(os.path.join(home, "models", "tiny-llama.gguf"), 30 * MB)
    age(os.path.join(home, "models", "tiny-llama.gguf"), 45)
    write(os.path.join(home, "Documents", "old-backup.tar.gz"), 18 * MB)
    age(os.path.join(home, "Documents", "old-backup.tar.gz"), 700)

    # Duplicates: same bytes in several places (and a hard link, which is NOT a duplicate)
    import random
    rnd = random.Random(42)
    photo = rnd.randbytes(3 * MB)
    for p in ("Pictures/beach.jpg", "Downloads/beach.jpg", "Pictures/Backup/beach (copy).jpg"):
        write(os.path.join(home, p), text="")
        with open(os.path.join(home, p), "wb") as f:
            f.write(photo)
    report = rnd.randbytes(2 * MB)
    for p in ("Documents/report-final.pdf", "Downloads/report-final.pdf"):
        os.makedirs(os.path.dirname(os.path.join(home, p)), exist_ok=True)
        with open(os.path.join(home, p), "wb") as f:
            f.write(report)
    song = rnd.randbytes(4 * MB)
    for p in ("Music/track01.flac", "Music/Old/track01.flac"):
        os.makedirs(os.path.dirname(os.path.join(home, p)), exist_ok=True)
        with open(os.path.join(home, p), "wb") as f:
            f.write(song)
    os.link(os.path.join(home, "Music", "track01.flac"), os.path.join(home, "Music", "hardlink.flac"))
    age(os.path.join(home, "Pictures"), 300)

    # Settings tuned for small test files, and 60 days of fake history for the charts
    os.makedirs(os.path.join(home, ".config", "reclaim"), exist_ok=True)
    with open(os.path.join(home, ".config", "reclaim", "settings.json"), "w") as f:
        f.write('{"large_min_mb": 10, "dup_min_mb": 1}\n')
    import json
    snaps, cleanups, free = [], [], 210e9
    for d in range(60, 0, -1):
        t = NOW - d * DAY
        free -= rnd.uniform(0.4e9, 2.2e9)
        if d in (45, 30, 12):
            freed = rnd.uniform(6e9, 18e9)
            free += freed
            cleanups.append({"t": int(t + 3600), "freed": int(freed), "kind": "cleanup", "count": rnd.randint(4, 14),
                             "items": ["npm cache", "Old system logs", "node_modules in old-webapp"]})
        snaps.append({"t": int(t), "free": int(free), "total": int(1000e9),
                      "reclaimable": int(rnd.uniform(10e9, 30e9)), "safe": int(rnd.uniform(5e9, 15e9))})
    cleanups.append({"t": int(NOW - 20 * DAY), "freed": int(4.2e9), "kind": "duplicates", "count": 9, "items": ["IMG_2041.jpg"]})
    cleanups.sort(key=lambda c: c["t"])
    os.makedirs(os.path.join(home, ".local", "share", "reclaim"), exist_ok=True)
    with open(os.path.join(home, ".local", "share", "reclaim", "history.json"), "w") as f:
        json.dump({"snapshots": snaps, "cleanups": cleanups}, f)

    # Data left behind by apps that are no longer installed
    blob_dir(os.path.join(home, "snap", "old-game-zx", "common", "saves"), 9)
    age(os.path.join(home, "snap", "old-game-zx"), 250)
    blob_dir(os.path.join(home, ".var", "app", "org.example.OldEditor", "cache"), 6)
    age(os.path.join(home, ".var", "app", "org.example.OldEditor"), 140)

    build_v2(home, rnd)

    # Trash and thumbnails
    write(os.path.join(home, ".local", "share", "Trash", "files", "old-movie.mkv"), 10 * MB)
    write(os.path.join(home, ".local", "share", "Trash", "info", "old-movie.mkv.trashinfo"), text="[Trash Info]\n")
    blob_dir(os.path.join(home, ".cache", "thumbnails", "large"), 2)


def fake_places(path):
    """A tiny Firefox history database: two visited pages, one of them bookmarked."""
    import sqlite3
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript("""
      CREATE TABLE moz_origins (id INTEGER PRIMARY KEY, prefix TEXT, host TEXT, frecency INTEGER);
      CREATE TABLE moz_places (id INTEGER PRIMARY KEY, url TEXT, title TEXT, visit_count INTEGER,
                               last_visit_date INTEGER, origin_id INTEGER);
      CREATE TABLE moz_historyvisits (id INTEGER PRIMARY KEY, place_id INTEGER, visit_date INTEGER);
      CREATE TABLE moz_bookmarks (id INTEGER PRIMARY KEY, type INTEGER, fk INTEGER, parent INTEGER, title TEXT);
      CREATE TABLE moz_annos (id INTEGER PRIMARY KEY, place_id INTEGER, content TEXT);
      CREATE TABLE moz_inputhistory (place_id INTEGER, input TEXT, use_count INTEGER);
      INSERT INTO moz_origins VALUES (1, 'https://', 'ubuntu.com', 10), (2, 'https://', 'secret.example', 10);
      INSERT INTO moz_places VALUES (1, 'https://ubuntu.com/', 'Ubuntu', 5, 1700000000000000, 1),
                                    (2, 'https://secret.example/', 'Secret', 3, 1700000000000000, 2);
      INSERT INTO moz_historyvisits VALUES (1, 1, 1700000000000000), (2, 2, 1700000000000000);
      INSERT INTO moz_bookmarks VALUES (1, 1, 1, 0, 'Ubuntu');
      INSERT INTO moz_annos VALUES (1, 2, 'download');
      INSERT INTO moz_inputhistory VALUES (2, 'sec', 1);
    """)
    con.commit()
    con.close()


def fake_photo(path, w, h, seed, brightness=0, fmt="png"):
    """A synthetic photo (smooth shapes plus grain) saved with GdkPixbuf."""
    import math
    import random
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    rnd = random.Random(seed)
    blobs = [(rnd.random(), rnd.random(), rnd.uniform(.1, .35), [rnd.randint(0, 255) for _ in range(3)]) for _ in range(6)]
    grain = random.Random(seed * 7 + w)
    buf = bytearray(w * h * 3)
    for y in range(h):
        for x in range(w):
            u, v = x / w, y / h
            c = [40 + 120 * v, 60 + 90 * u, 120 + 60 * math.sin(u * 3)]
            for bx, by, r, col in blobs:
                d = math.hypot(u - bx, v - by)
                if d < r:
                    k = 1 - d / r
                    c = [c[i] * (1 - k) + col[i] * k for i in range(3)]
            n = grain.randint(-14, 14)
            i = (y * w + x) * 3
            buf[i:i + 3] = bytes(max(0, min(255, int(ch + brightness + n))) for ch in c)
    pb = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(buf)), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if fmt == "jpeg":
        pb.savev(path, "jpeg", ["quality"], ["92"])
    else:
        pb.savev(path, "png", [], [])


def build_v2(home, rnd):
    """Browsers, desktop-app caches, privacy files, clutter, similar photos,
    AppImages and a startup entry."""
    # Chrome: cache (safe, pre-selected) + history/cookies (privacy, never pre-selected)
    prof = os.path.join(home, ".config", "google-chrome", "Default")
    write(os.path.join(prof, "Preferences"), text="{}\n")
    write(os.path.join(prof, "Bookmarks"), text='{"roots": {}}\n')
    write(os.path.join(prof, "History"), 600 * 1024)
    write(os.path.join(prof, "Cookies"), 200 * 1024)
    blob_dir(os.path.join(prof, "GPUCache"), 2, files=2)
    blob_dir(os.path.join(home, ".cache", "google-chrome", "Default", "Cache", "Cache_Data"), 9)
    blob_dir(os.path.join(home, ".cache", "google-chrome", "Default", "Code Cache", "js"), 3)
    # Firefox
    ff = os.path.join(home, ".mozilla", "firefox", "abcd1234.default-release")
    write(os.path.join(ff, "prefs.js"), text="// prefs\n")
    fake_places(os.path.join(ff, "places.sqlite"))
    write(os.path.join(ff, "cookies.sqlite"), 300 * 1024)
    write(os.path.join(ff, "formhistory.sqlite"), 100 * 1024)
    blob_dir(os.path.join(home, ".cache", "mozilla", "firefox", "abcd1234.default-release", "cache2", "entries"), 7)
    # Electron app (VS Code): caches go, settings stay
    code = os.path.join(home, ".config", "Code")
    write(os.path.join(code, "User", "settings.json"), text='{"editor.fontSize": 14}\n')
    blob_dir(os.path.join(code, "Cache", "Cache_Data"), 4)
    blob_dir(os.path.join(code, "Code Cache", "js"), 2)
    blob_dir(os.path.join(code, "GPUCache"), 1, files=1)
    blob_dir(os.path.join(code, "CachedData", "abc123"), 3)
    # Spotify (known app cache, safe) and an unknown app cache (review)
    blob_dir(os.path.join(home, ".cache", "spotify", "Data"), 6)
    blob_dir(os.path.join(home, ".cache", "someapp", "blobs"), 3)
    blob_dir(os.path.join(home, ".var", "app", "org.gnome.Maps", "cache", "tiles"), 2)
    write(os.path.join(home, ".var", "app", "org.gnome.Maps", "data", "places.json"), text="[]\n")
    # Privacy: recent files list
    write(os.path.join(home, ".local", "share", "recently-used.xbel"),
          text='<?xml version="1.0"?>\n<xbel version="1.0"><bookmark href="file:///secret.pdf"/></xbel>\n')
    # Installers in Downloads (review, go to the Trash) and an AppImage app with a menu entry
    write(os.path.join(home, "Downloads", "zoom_amd64.deb"), 4 * MB)
    age(os.path.join(home, "Downloads", "zoom_amd64.deb"), 90)
    write(os.path.join(home, "Downloads", "Etcher-1.18.11-x86_64.AppImage"), 3 * MB)
    krita = os.path.join(home, "Applications", "krita-5.2.2-x86_64.AppImage")
    write(krita, 5 * MB)
    os.chmod(krita, 0o755)
    write(os.path.join(home, ".local", "share", "applications", "appimagekit-krita.desktop"),
          text=f"[Desktop Entry]\nType=Application\nName=Krita\nComment=Digital painting\nExec={krita} %F\n")
    # Startup apps: one of the user's own
    write(os.path.join(home, ".config", "autostart", "fake-sync.desktop"),
          text="[Desktop Entry]\nType=Application\nName=Fake Sync Client\nComment=Syncs files at login\nExec=fake-sync --tray\n")
    # Clutter: empty folders (one nested), empty files, broken shortcuts
    for d in ("Documents/old-project/drafts", "Pictures/Empty Album", "Downloads/unzipped/a/b/c"):
        os.makedirs(os.path.join(home, d), exist_ok=True)
    os.makedirs(os.path.join(home, "Templates"), exist_ok=True)
    write(os.path.join(home, "Templates", "Empty Document"), text="")        # intentional: never listed
    write(os.path.join(home, "Documents", "todo-empty.txt"), text="")
    write(os.path.join(home, "Downloads", "download (1).part"), text="")
    write(os.path.join(home, "code", "old-webapp", "src", "__init__.py"), text="")  # inside a project: never listed
    age(os.path.join(home, "code", "old-webapp"), 120)
    os.makedirs(os.path.join(home, "Desktop"), exist_ok=True)
    os.symlink("/nonexistent/old-game/start.sh", os.path.join(home, "Desktop", "Old Game"))
    os.makedirs(os.path.join(home, ".local", "bin"), exist_ok=True)
    os.symlink("/opt/gone/tool", os.path.join(home, ".local", "bin", "oldtool"))
    # Similar photos: an original, a smaller JPEG copy and a brightened edit; plus an unrelated photo
    sim = os.path.join(home, "Pictures", "Trip")
    fake_photo(os.path.join(sim, "sunset.png"), 480, 320, seed=7)
    fake_photo(os.path.join(sim, "sunset-small.jpg"), 240, 160, seed=7, fmt="jpeg")
    fake_photo(os.path.join(sim, "sunset-edited.jpg"), 480, 320, seed=7, brightness=18, fmt="jpeg")
    fake_photo(os.path.join(sim, "forest.png"), 480, 320, seed=99)
    fake_photo(os.path.join(home, "Pictures", "Phone", "IMG_2041.jpg"), 420, 300, seed=31, fmt="jpeg")
    fake_photo(os.path.join(home, "Pictures", "Phone", "IMG_2041-1.jpg"), 420, 300, seed=31, brightness=-10, fmt="jpeg")


def save_times(root, out):
    """Copying the backup counts as reading it, which bumps access times. Save
    the intended times so reset_testdata.sh can put them back."""
    import json
    times = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for n in dirnames + filenames:
            p = os.path.join(dirpath, n)
            st = os.lstat(p)
            times[os.path.relpath(p, root)] = [st.st_atime, st.st_mtime]
    with open(out, "w") as f:
        json.dump(times, f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="rebuild the backup even if it exists")
    args = ap.parse_args()
    root = os.path.abspath(ROOT)
    backup = os.path.join(root, "backup")
    if os.path.exists(backup) and not args.force:
        print(f"{backup} already exists. Use scripts/reset_testdata.sh to refresh main, "
              "or --force to rebuild.", file=sys.stderr)
        return 1
    for d in (backup, os.path.join(root, "main")):
        if os.path.exists(d):
            subprocess.run(["chmod", "-R", "u+w", d], check=True)
            shutil.rmtree(d)
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, ".reclaim-ignore"), "w") as f:
        f.write("Fake data for testing Reclaim. Reclaim never scans folders that contain this file.\n")
    build(backup)
    save_times(backup, os.path.join(root, "times.json"))
    subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), "reset_testdata.sh")], check=True)
    print(f"Created {backup} (master) and {os.path.join(root, 'main')} (working copy).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
