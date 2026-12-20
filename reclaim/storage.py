"""Storage analysis: drives, folder sizes, large files, duplicates, and a
freedesktop.org-compatible Trash (so personal files can always be restored)."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import time
import urllib.parse
from collections import defaultdict

from .util import IGNORE_MARKER, check_deletable, run

REAL_FS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "vfat", "exfat", "ntfs", "ntfs3",
           "fuseblk", "zfs", "jfs", "bcachefs", "reiserfs"}
MIN_DISK = 512 * 1024 * 1024  # hide tiny partitions such as the EFI one


# ---- drives -------------------------------------------------------------------

def _unescape_mount(p: str) -> str:
    return p.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def _device_models() -> dict[str, dict]:
    """/dev/xxx -> {model, kind} using lsblk; partitions inherit their disk's model."""
    rc, out, _ = run(["lsblk", "-J", "-b", "-e", "7", "-o", "NAME,MODEL,TRAN,ROTA,TYPE"])
    result: dict[str, dict] = {}
    if rc != 0:
        return result
    try:
        tree = json.loads(out).get("blockdevices", [])
    except ValueError:
        return result

    def walk(nodes, parent):
        for n in nodes:
            model = (n.get("model") or parent.get("model") or "").strip()
            tran = n.get("tran") or parent.get("tran") or ""
            rota = n.get("rota") if n.get("rota") is not None else parent.get("rota")
            kind = "NVMe SSD" if tran == "nvme" else ("USB drive" if tran == "usb" else
                                                      ("HDD" if rota else "SSD"))
            info = {"model": model, "tran": tran, "rota": rota, "kind": kind}
            result["/dev/" + n["name"]] = info
            walk(n.get("children", []), info)
    walk(tree, {})
    return result


def parse_udisks_health(objects: dict) -> dict[str, dict]:
    """udisks2 managed objects -> {"/dev/xxx": {ok, temp_c, hours, warnings}} for every block
    device (partitions included) whose drive reports SMART data."""
    drives = {}
    for path, ifs in objects.items():
        nvme, ata = ifs.get("org.freedesktop.UDisks2.NVMe.Controller"), ifs.get("org.freedesktop.UDisks2.Drive.Ata")
        if nvme and nvme.get("SmartUpdated"):
            warn = [str(w) for w in nvme.get("SmartCriticalWarning", [])]
            t = nvme.get("SmartTemperature") or 0
            drives[path] = {"ok": not warn, "warnings": warn, "temp_c": round(t - 273.15) if t else None,
                            "hours": nvme.get("SmartPowerOnHours")}
        elif ata and ata.get("SmartSupported") and ata.get("SmartEnabled") and ata.get("SmartUpdated"):
            t = ata.get("SmartTemperature") or 0
            bad = bool(ata.get("SmartFailing")) or (ata.get("SmartNumAttributesFailing") or 0) > 0
            drives[path] = {"ok": not bad, "warnings": ["SMART reports the drive is failing"] if bad else [],
                            "temp_c": round(t - 273.15) if t else None,
                            "hours": (ata.get("SmartPowerOnSeconds") or 0) // 3600 or None}
    out = {}
    for path, ifs in objects.items():
        b = ifs.get("org.freedesktop.UDisks2.Block")
        if b and b.get("Drive") in drives:
            dev = bytes(b.get("Device", b"")).rstrip(b"\0").decode(errors="replace")
            if dev:
                out[dev] = drives[b["Drive"]]
    return out


def drive_health() -> dict[str, dict]:
    try:
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        r = bus.call_sync("org.freedesktop.UDisks2", "/org/freedesktop/UDisks2", "org.freedesktop.DBus.ObjectManager",
                          "GetManagedObjects", None, None, Gio.DBusCallFlags.NONE, 3000, None)
        return parse_udisks_health(r.unpack()[0])
    except Exception:
        return {}


def disks(home: str) -> list[dict]:
    """Mounted real filesystems with usage, the system and home drives first."""
    models = _device_models()
    health = drive_health()
    seen, out = set(), []
    try:
        lines = open("/proc/mounts").read().splitlines()
    except OSError:
        lines = []
    home_dev = os.stat(home).st_dev if os.path.exists(home) else None
    for line in lines:
        parts = line.split()
        if len(parts) < 3 or parts[2] not in REAL_FS:
            continue
        dev, mnt, fstype = parts[0], _unescape_mount(parts[1]), parts[2]
        if dev in seen:
            continue
        try:
            st = os.statvfs(mnt)
            mdev = os.stat(mnt).st_dev
        except OSError:
            continue
        total = st.f_blocks * st.f_frsize
        if total < MIN_DISK:
            continue
        seen.add(dev)
        free = st.f_bavail * st.f_frsize
        info = models.get(os.path.realpath(dev), {})
        label = ("System" if mnt == "/" else
                 "Home" if mdev == home_dev else os.path.basename(mnt) or mnt)
        out.append({
            "device": dev, "mount": mnt, "fstype": fstype, "label": label,
            "total": total, "free": free, "used": total - st.f_bfree * st.f_frsize,
            "model": info.get("model", ""), "kind": info.get("kind", ""),
            "has_home": mdev == home_dev, "st_dev": mdev,
            "health": health.get(os.path.realpath(dev)) or health.get(dev),
        })
    out.sort(key=lambda d: (d["mount"] != "/", not d["has_home"], d["mount"]))
    return out


def disk_of(path: str, disk_list: list[dict]) -> str | None:
    """Mount point of the disk a path lives on (walks up to an existing parent)."""
    p = path
    while p and not os.path.exists(p):
        p = os.path.dirname(p)
    try:
        dev = os.stat(p or "/").st_dev
    except OSError:
        return None
    for d in disk_list:
        if d["st_dev"] == dev:
            return d["mount"]
    return None


# ---- folder sizes ---------------------------------------------------------------

def du_tree(root: str, depth: int = 3, max_children: int = 40) -> dict:
    """Folder size tree under root (same filesystem), using du for speed.

    Each node: {name, path, size, files, children}. `files` is the size of
    files directly inside the folder. Small children beyond max_children are
    folded into one "other" node.
    """
    rc, out, err = run(["du", "-x", "-B1", "-d", str(depth), "--null", root], timeout=900)
    sizes: dict[str, int] = {}
    for rec in out.split("\0"):
        size, _, p = rec.partition("\t")
        if p and size.strip().isdigit():
            sizes[p] = int(size)
    kids: dict[str, list[str]] = defaultdict(list)
    for p in sizes:
        if p != root:
            kids[os.path.dirname(p)].append(p)

    def build(p: str, level: int) -> dict:
        children = sorted(kids.get(p, []), key=lambda c: -sizes[c])
        node = {"name": os.path.basename(p) or p, "path": p, "size": sizes.get(p, 0), "children": []}
        child_nodes = [build(c, level + 1) if level < depth else
                       {"name": os.path.basename(c), "path": c, "size": sizes[c], "children": []}
                       for c in children[:max_children]]
        rest = children[max_children:]
        if rest:
            child_nodes.append({"name": f"{len(rest)} other folders", "path": None,
                                "size": sum(sizes[c] for c in rest), "children": [], "other": True})
        node["children"] = child_nodes
        node["files"] = max(0, node["size"] - sum(sizes[c] for c in children))
        return node

    tree = build(root, 1) if root in sizes else {"name": os.path.basename(root), "path": root,
                                                 "size": 0, "files": 0, "children": []}
    tree["partial"] = rc != 0 and "denied" in err.lower()
    return tree


# ---- large files ----------------------------------------------------------------

FILE_TYPES = {
    "video": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".ts"},
    "archive": {".zip", ".tar", ".gz", ".tgz", ".xz", ".zst", ".bz2", ".7z", ".rar", ".deb", ".rpm", ".appimage"},
    "disk": {".iso", ".img", ".qcow2", ".vdi", ".vmdk", ".vhd", ".vhdx", ".raw"},
    "audio": {".mp3", ".flac", ".wav", ".m4a", ".ogg", ".opus", ".aac"},
    "image": {".jpg", ".jpeg", ".png", ".gif", ".heic", ".raw", ".cr2", ".nef", ".psd", ".tif", ".tiff", ".webp"},
    "model": {".gguf", ".safetensors", ".bin", ".pt", ".pth", ".onnx", ".ckpt"},
    "document": {".pdf", ".docx", ".pptx", ".xlsx", ".odt", ".epub"},
}


def file_type(name: str) -> str:
    ext = os.path.splitext(name.lower())[1]
    for t, exts in FILE_TYPES.items():
        if ext in exts:
            return t
    return "other"


def _marker_files(home: str) -> list[str]:
    rc, out, _ = run(["find", home, "-xdev", "-name", IGNORE_MARKER, "-type", "f", "-print0"], timeout=300)
    return [p for p in out.split("\0") if p]


def large_files(home: str, min_bytes: int, limit: int = 400) -> list[dict]:
    ignored = [os.path.dirname(p) for p in _marker_files(home)]
    prune = []
    for d in ignored:
        prune += ["-not", "-path", d + "/*"]
    rc, out, _ = run(["find", home, "-xdev", "-type", "f", "-size", f"+{max(1, min_bytes // 1024)}k",
                      "-not", "-path", os.path.join(home, ".local/share/Trash") + "/*", *prune,
                      "-printf", r"%s\0%b\0%A@\0%T@\0%p\0"], timeout=900)
    f = out.split("\0")
    files = []
    for i in range(0, len(f) - 4, 5):
        try:
            size, blocks, at, mt, p = int(f[i]), int(f[i + 1]), float(f[i + 2]), float(f[i + 3]), f[i + 4]
        except ValueError:
            continue
        if size < min_bytes:
            continue
        files.append({"path": p, "name": os.path.basename(p), "dir": os.path.dirname(p),
                      "size": size, "disk_size": blocks * 512, "atime": at, "mtime": mt,
                      "last_used": max(at, mt), "type": file_type(p)})
    files.sort(key=lambda x: -x["size"])
    return files[:limit]


# ---- duplicates -----------------------------------------------------------------

SKIP_DIRS = {"node_modules", "target", "__pycache__", ".git", "site-packages", "snap"}


def _candidate_files(home: str, min_bytes: int, cancelled):
    for dirpath, dirnames, filenames in os.walk(home):
        if IGNORE_MARKER in filenames:
            dirnames[:] = []
            continue
        if cancelled():
            return
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS
                       and not os.path.exists(os.path.join(dirpath, d, "pyvenv.cfg"))]
        for n in filenames:
            p = os.path.join(dirpath, n)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            # Files with several hard links share their data: trashing one frees nothing.
            if stat.S_ISREG(st.st_mode) and st.st_size >= max(min_bytes, 1) and st.st_nlink == 1:
                yield p, st


def _hash(path: str, partial: bool) -> str | None:
    h = hashlib.blake2b(digest_size=20)
    try:
        with open(path, "rb") as f:
            if partial:
                h.update(f.read(65536))
                size = os.fstat(f.fileno()).st_size
                if size > 131072:
                    f.seek(size - 65536)
                    h.update(f.read(65536))
            else:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def find_duplicates(home: str, min_bytes: int, progress=lambda d: None, cancelled=lambda: False) -> dict:
    """Groups of identical files. Size -> first/last 64 KB -> full hash.
    Hard links to the same file are not duplicates."""
    t0 = time.time()
    by_size: dict[int, list] = defaultdict(list)
    seen_inodes = set()
    scanned = 0
    for p, st in _candidate_files(home, min_bytes, cancelled):
        key = (st.st_dev, st.st_ino)
        if key in seen_inodes:
            continue
        seen_inodes.add(key)
        by_size[st.st_size].append((p, st))
        scanned += 1
        if scanned % 2000 == 0:
            progress({"phase": "listing", "files": scanned})
    candidates = [g for g in by_size.values() if len(g) > 1]
    from .finders import load_cache, save_cache
    cache, cache_dirty = load_cache(home, "file-hashes.json"), False

    def full_hash(p, st):
        nonlocal cache_dirty
        key = [st.st_size, st.st_mtime_ns, st.st_ino]
        c = cache.get(p)
        if c and c[:3] == key:
            return c[3]
        h = _hash(p, False)
        if h:
            cache[p] = key + [h]
            cache_dirty = True
        return h
    total = sum(len(g) for g in candidates)
    done, last_emit = 0, 0.0
    groups = []
    for g in candidates:
        if cancelled():
            break
        stage: dict[str, list] = defaultdict(list)
        for p, st in g:
            stage[_hash(p, True)].append((p, st))
            done += 1
            if time.time() - last_emit > 0.2:
                last_emit = time.time()
                progress({"phase": "hashing", "done": done, "total": total, "files": scanned})
        for key, sub in stage.items():
            if key is None or len(sub) < 2:
                continue
            full: dict[str, list] = defaultdict(list)
            for p, st in sub:
                full[full_hash(p, st)].append((p, st))
            for fkey, same in full.items():
                if fkey is None or len(same) < 2:
                    continue
                size = same[0][1].st_size
                same.sort(key=lambda x: (x[1].st_mtime, len(x[0])))
                groups.append({
                    "id": fkey, "size": size, "name": os.path.basename(same[0][0]),
                    "type": file_type(same[0][0]), "wasted": size * (len(same) - 1),
                    "files": [{"path": p, "dir": os.path.dirname(p), "mtime": st.st_mtime} for p, st in same],
                })
    groups.sort(key=lambda g: -g["wasted"])
    if cache_dirty:
        save_cache(home, "file-hashes.json", {k: v for k, v in cache.items() if os.path.exists(k)})
    return {"groups": groups, "files_scanned": scanned, "wasted": sum(g["wasted"] for g in groups),
            "seconds": round(time.time() - t0, 1), "cancelled": cancelled()}


# ---- trash ----------------------------------------------------------------------

def trash(path: str, home: str) -> str:
    """Move a file or folder inside home to the home Trash (freedesktop.org
    spec), so it can be restored from the Files app. Returns the trashed name."""
    min_depth = 2 if os.path.isdir(path) and not os.path.islink(path) else 1
    real = check_deletable(path, home, min_depth=min_depth)
    trash_dir = os.path.join(os.path.realpath(home), ".local", "share", "Trash")
    if real.startswith(trash_dir + os.sep):
        raise ValueError("already in the Trash")
    files_dir, info_dir = os.path.join(trash_dir, "files"), os.path.join(trash_dir, "info")
    os.makedirs(files_dir, exist_ok=True)
    os.makedirs(info_dir, exist_ok=True)
    if os.lstat(real).st_dev != os.stat(trash_dir).st_dev:
        raise ValueError("on a different drive than the Trash")
    base = os.path.basename(real)
    name, n = base, 1
    while True:
        try:
            fd = os.open(os.path.join(info_dir, name + ".trashinfo"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            n += 1
            stem, ext = os.path.splitext(base)
            name = f"{stem}.{n}{ext}"
    with os.fdopen(fd, "w") as f:
        f.write(f"[Trash Info]\nPath={urllib.parse.quote(real)}\n"
                f"DeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
    try:
        os.rename(real, os.path.join(files_dir, name))
    except OSError:
        os.unlink(os.path.join(info_dir, name + ".trashinfo"))
        raise
    return name
