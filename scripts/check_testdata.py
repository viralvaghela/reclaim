#!/usr/bin/env python3
"""After 'reclaim --home testdata/main clean --selected -y', check that the
right things are gone and everything else survived."""
import os
import sys

home = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                       os.path.join(os.path.dirname(__file__), "..", "testdata", "main"))
J = lambda *p: os.path.join(home, *p)  # noqa: E731

must_be_gone = [
    J("code/old-webapp/node_modules"),
    J("code/monorepo/packages/api/node_modules"),
    J("code/monorepo/packages/web/node_modules"),
    J("code/rust-tool/target"),
    J("code/ml-experiment/.venv"),
    J(".android/avd/Pixel_4_API_30.avd"),
    J(".android/avd/Pixel_4_API_30.ini"),
    J(".cache/pip/http"), J(".cache/uv/wheels"), J(".npm/_cacache/content-v2"),
    J(".cargo/registry/cache/part0.bin"), J(".cache/go-build/ro"), J(".gradle/caches/modules-2"),
    J(".cache/thumbnails/large"),
    # browser and desktop-app caches (safe, pre-selected)
    J(".cache/google-chrome/Default/Cache"), J(".config/google-chrome/Default/GPUCache/part0.bin"),
    J(".cache/mozilla/firefox/abcd1234.default-release"),
    J(".config/Code/Cache/Cache_Data"), J(".config/Code/CachedData/abc123"), J(".cache/spotify/Data"),
]
must_survive = [
    J("Documents/important.txt"), J(".ssh/id_ed25519"),
    J("code/old-webapp/package.json"), J("code/old-webapp/src/index.js"),
    J("code/active-webapp/node_modules"),          # recently used: not pre-selected
    J("scratch/orphan/env"),                       # no requirements file: not pre-selected
    J("code/trap/node_modules"),                   # symlink: never touched
    J("Pictures/target/photo.jpg"),                # not a Rust project
    J("Downloads/SomeEditor/resources/app/node_modules"),  # installed app: never listed
    J("code/no-lock/node_modules"),                # no lockfile: not pre-selected
    J(".cache/huggingface/hub"),                   # review item: not pre-selected
    J(".android/avd/Pixel_8_API_35.avd"),          # recently used emulator
    J(".local/share/Trash/files/old-movie.mkv"),   # trash is review-only
    J(".cache/pip"), J(".npm/_cacache"),           # cache folders are emptied, not removed
    J(".config/Code/User/settings.json"),          # app settings, next to its cache
    J(".config/google-chrome/Default/History"),    # privacy items are never pre-selected
    J(".config/google-chrome/Default/Cookies"), J(".config/google-chrome/Default/Bookmarks"),
    J(".mozilla/firefox/abcd1234.default-release/places.sqlite"),
    J(".mozilla/firefox/abcd1234.default-release/cookies.sqlite"),
    J(".local/share/recently-used.xbel"),
    J(".cache/someapp/blobs"), J(".var/app/org.gnome.Maps/cache/tiles"),  # unknown app caches: review only
    J("Downloads/zoom_amd64.deb"), J("Applications/krita-5.2.2-x86_64.AppImage"),  # installers: review only
    J("Pictures/Trip/sunset-small.jpg"), J("Documents/todo-empty.txt"),
]

# The master copy must still have everything a clean is expected to remove; otherwise a
# "removed" check would pass for things that never existed.
backup = os.path.join(os.path.dirname(home), "backup")
bad = [f"FIXTURE MISSING in backup (rebuild with make_testdata.py --force): {os.path.relpath(p, home)}"
       for p in must_be_gone if os.path.isdir(backup) and not os.path.lexists(os.path.join(backup, os.path.relpath(p, home)))]
bad += [f"still there: {p}" for p in must_be_gone if os.path.lexists(p)]
bad += [f"MISSING:     {p}" for p in must_survive if not os.path.lexists(p)]
if not os.path.isfile(J("code/trap/node_modules/important.txt")):
    bad.append("MISSING:     symlink target Documents/important.txt via trap")
for b in bad:
    print(b)
print("FAIL" if bad else f"PASS: {len(must_be_gone)} removed, {len(must_survive)} kept as expected")
sys.exit(1 if bad else 0)
