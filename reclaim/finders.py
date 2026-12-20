"""File finders beyond large files and duplicates:

  clutter         empty folders, empty files and broken shortcuts (symlinks)
  similar images  photos that look alike (resized, re-saved, slightly edited),
                  found with a perceptual "difference hash"

Everything found here is in the home folder and goes to the Trash.
"""
from __future__ import annotations

import json
import os
import stat
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from .util import IGNORE_MARKER

# ---- clutter ---------------------------------------------------------------------------

SKIP_DIRS = {"node_modules", "target", "__pycache__", "site-packages", "snap", "Templates", "venv", ".venv"}
PROJECT_MARKERS = (".git", ".hg", ".svn", "package.json", "Cargo.toml", "pyproject.toml", "go.mod", "pom.xml",
                   "build.gradle", "CMakeLists.txt", "Makefile", "meson.build")
# Empty files that mean something: package markers, keep-files, lock files.
KEEP_EMPTY = {"__init__.py", "py.typed", "LOCK", "lock", ".gitkeep", ".keep", ".nomedia"}
# Hidden folders where broken shortcuts are common and worth fixing.
LINK_DIRS = (".local/bin", ".local/share/applications", ".config/autostart")


def find_clutter(home: str, excluded=lambda p: False, limit: int = 5000) -> dict:
    """Walk the home folder (not hidden folders, not inside projects).

    empty_dirs: top-most folders with nothing in them (or only empty folders),
    at least two levels below home. empty_files: zero-byte files. broken_links:
    symlinks whose target doesn't exist."""
    t0 = time.time()
    empty_dirs, empty_files, broken = [], [], []
    try:
        home_dev = os.stat(home).st_dev
    except OSError:
        return {"empty_dirs": [], "empty_files": [], "broken_links": [], "seconds": 0}

    def link_entry(path):
        try:
            target = os.readlink(path)
        except OSError:
            target = ""
        try:
            mtime = os.lstat(path).st_mtime
        except OSError:
            mtime = 0
        return {"path": path, "dir": os.path.dirname(path), "name": os.path.basename(path),
                "target": target, "mtime": mtime}

    def walk(d: str, depth: int) -> bool:
        """True if d is empty (holds nothing, or only empty folders)."""
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            return False
        if depth > 0 and any(e.name in PROJECT_MARKERS or e.name == IGNORE_MARKER for e in entries):
            return False  # empty folders and files inside projects are usually intentional
        empty, empty_children = True, []
        for e in entries:
            if excluded(e.path):
                empty = False
                continue
            try:
                if e.is_symlink():
                    empty = False
                    if not os.path.exists(e.path):
                        broken.append(link_entry(e.path))
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.name.startswith(".") or e.name in SKIP_DIRS or e.stat(follow_symlinks=False).st_dev != home_dev:
                        empty = False
                        continue
                    if depth < 30 and walk(e.path, depth + 1):
                        empty_children.append(e.path)
                    else:
                        empty = False
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                empty = False
                continue
            empty = False
            if stat.S_ISREG(st.st_mode) and st.st_size == 0 and not e.name.startswith(".") \
                    and e.name not in KEEP_EMPTY and not e.name.endswith(".lock") and depth >= 1:
                empty_files.append({"path": e.path, "dir": d, "name": e.name, "mtime": st.st_mtime})
        if not empty or depth <= 1:
            for c in empty_children:
                if depth + 1 >= 2:
                    try:
                        mtime = os.lstat(c).st_mtime
                    except OSError:
                        mtime = 0
                    empty_dirs.append({"path": c, "dir": d, "name": os.path.basename(c), "mtime": mtime,
                                       "nested": _count_dirs(c)})
        return empty and depth >= 2

    walk(home, 0)
    for rel in LINK_DIRS:
        d = os.path.join(home, rel)
        if not os.path.isdir(d) or os.path.islink(d):
            continue
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_symlink() and not os.path.exists(e.path) and not any(b["path"] == e.path for b in broken):
                        broken.append(link_entry(e.path))
        except OSError:
            pass
    key = lambda x: x["path"]  # noqa: E731
    return {"empty_dirs": sorted(empty_dirs, key=key)[:limit], "empty_files": sorted(empty_files, key=key)[:limit],
            "broken_links": sorted(broken, key=key)[:limit], "seconds": round(time.time() - t0, 1)}


def _count_dirs(path: str) -> int:
    n = 0
    for _dp, dirs, _files in os.walk(path):
        n += len(dirs)
    return n


# ---- similar images ------------------------------------------------------------------------

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif"}
IMAGE_SKIP = {"node_modules", "target", "__pycache__", "site-packages", "snap", "icons", "venv", ".venv"}
SIMILARITY = {"high": 3, "medium": 6, "low": 10}  # max differing bits out of 64


def _pixbuf():
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    return GdkPixbuf


def dhash(path: str) -> tuple[int, int, int] | None:
    """(64-bit difference hash, width, height), or None if it can't be read.
    The picture is shrunk to 9x8 grey pixels; each bit says whether a pixel is
    brighter than its right-hand neighbour. Resizing, re-compressing or small
    colour changes keep almost all bits the same."""
    GdkPixbuf = _pixbuf()
    try:
        info = GdkPixbuf.Pixbuf.get_file_info(path)
        if not info or info[0] is None:
            return None
        w, h = info[1], info[2]
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 9, 8, False)
    except Exception:
        return None
    if pb.get_width() != 9 or pb.get_height() != 8:
        pb = pb.scale_simple(9, 8, GdkPixbuf.InterpType.BILINEAR)
    px, stride, nch = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
    bits = 0
    for y in range(8):
        row = [px[y * stride + x * nch] * 299 + px[y * stride + x * nch + 1] * 587 + px[y * stride + x * nch + 2] * 114
               for x in range(9)]
        for x in range(8):
            bits = (bits << 1) | (row[x] > row[x + 1])
    return bits, w, h


def _image_files(home: str, min_bytes: int, cancelled):
    for dirpath, dirnames, filenames in os.walk(home):
        if IGNORE_MARKER in filenames:
            dirnames[:] = []
            continue
        if cancelled():
            return
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in IMAGE_SKIP]
        for n in filenames:
            if os.path.splitext(n)[1].lower() not in IMAGE_EXTS:
                continue
            p = os.path.join(dirpath, n)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode) and st.st_size >= min_bytes:
                yield p, st


def _cache_path(home: str, name: str) -> str:
    return os.path.join(home, ".cache", "reclaim", name)


def load_cache(home: str, name: str) -> dict:
    try:
        with open(_cache_path(home, name)) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(home: str, name: str, data: dict, max_entries: int = 200_000) -> None:
    p = _cache_path(home, name)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if len(data) > max_entries:
            data = dict(list(data.items())[-max_entries:])
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, p)
    except OSError:
        pass


def group_similar(hashes: list[tuple[str, int]], max_dist: int) -> list[list[str]]:
    """Group paths whose hashes differ in at most max_dist bits.
    Splits the 64 bits into max_dist + 1 pieces: two hashes that close must
    share at least one identical piece, so only those pairs are compared."""
    n = len(hashes)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    pieces = max_dist + 1
    width = -(-64 // pieces)
    for k in range(pieces):
        shift = k * width
        mask = (1 << min(width, 64 - shift)) - 1 if shift < 64 else 0
        buckets: dict[int, list[int]] = defaultdict(list)
        for i, (_p, h) in enumerate(hashes):
            buckets[(h >> shift) & mask].append(i)
        for idx in buckets.values():
            if len(idx) < 2 or len(idx) > 2000:  # a giant bucket is a flat colour; skip it
                continue
            for a in range(len(idx)):
                for b in range(a + 1, len(idx)):
                    i, j = idx[a], idx[b]
                    if find(i) != find(j) and bin(hashes[i][1] ^ hashes[j][1]).count("1") <= max_dist:
                        parent[find(i)] = find(j)
    groups: dict[int, list[str]] = defaultdict(list)
    for i, (p, _h) in enumerate(hashes):
        groups[find(i)].append(p)
    return [g for g in groups.values() if len(g) > 1]


def find_similar_images(home: str, similarity: str = "medium", min_bytes: int = 8_000,
                        progress=lambda d: None, cancelled=lambda: False) -> dict:
    t0 = time.time()
    max_dist = SIMILARITY.get(similarity, SIMILARITY["medium"])
    files = []
    seen = set()
    for p, st in _image_files(home, min_bytes, cancelled):
        if (st.st_dev, st.st_ino) in seen:
            continue  # hard links are the same picture
        seen.add((st.st_dev, st.st_ino))
        files.append((p, st))
        if len(files) % 500 == 0:
            progress({"phase": "listing", "files": len(files)})
    cache = load_cache(home, "image-hashes.json")
    info: dict[str, dict] = {}
    todo = []
    for p, st in files:
        c = cache.get(p)
        if c and c[0] == st.st_size and c[1] == int(st.st_mtime):
            if c[2]:  # None: not a readable picture
                info[p] = {"hash": int(c[2], 16), "w": c[3], "h": c[4], "size": st.st_size, "mtime": st.st_mtime}
        else:
            todo.append((p, st))
    done, last = 0, 0.0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for (p, st), r in zip(todo, ex.map(lambda f: None if cancelled() else dhash(f[0]), todo)):
            done += 1
            if r:
                info[p] = {"hash": r[0], "w": r[1], "h": r[2], "size": st.st_size, "mtime": st.st_mtime}
                cache[p] = [st.st_size, int(st.st_mtime), f"{r[0]:016x}", r[1], r[2]]
            elif not cancelled():
                cache[p] = [st.st_size, int(st.st_mtime), None, 0, 0]
            if time.time() - last > 0.2:
                last = time.time()
                progress({"phase": "hashing", "done": done, "total": len(todo), "files": len(files)})
    if todo:
        save_cache(home, "image-hashes.json", {k: v for k, v in cache.items() if os.path.exists(k)})
    groups = []
    for g in group_similar([(p, i["hash"]) for p, i in info.items()], max_dist):
        entries = [{"path": p, "dir": os.path.dirname(p), "name": os.path.basename(p), **info[p]} for p in g]
        for e in entries:
            e["hash"] = f"{e['hash']:016x}"
        entries.sort(key=lambda e: (-(e["w"] * e["h"]), -e["size"], e["mtime"]))
        groups.append({"id": entries[0]["path"], "files": entries,
                       "savings": sum(e["size"] for e in entries[1:])})
    groups.sort(key=lambda g: -g["savings"])
    return {"groups": groups, "files_scanned": len(files), "hashed": len(todo),
            "savings": sum(g["savings"] for g in groups), "seconds": round(time.time() - t0, 1),
            "cancelled": cancelled(), "similarity": similarity}


def thumbnail(path: str, size: int = 200) -> str | None:
    """A small JPEG of an image as a data: URI (the UI may only load its own files)."""
    import base64
    GdkPixbuf = _pixbuf()
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, True)
        if pb.get_has_alpha():
            pb = pb.composite_color_simple(pb.get_width(), pb.get_height(), GdkPixbuf.InterpType.BILINEAR,
                                           255, 8, 0x2a2f3a, 0x323846)
        ok, data = pb.save_to_bufferv("jpeg", ["quality"], ["82"])
        return "data:image/jpeg;base64," + base64.b64encode(data).decode() if ok else None
    except Exception:
        return None
