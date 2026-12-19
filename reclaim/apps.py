"""Installed apps (snap and Flatpak) with sizes, icons and last use, plus
leftover data from apps that were removed.

Only GUI apps are listed (those with a desktop entry), so runtimes, bases and
other plumbing can never be uninstalled from here.
"""
from __future__ import annotations

import base64
import configparser
import glob
import os
import re

from .parsers import parse_size
from .util import disk_usage, run

SNAP_DESKTOP = "/var/lib/snapd/desktop/applications"
NEVER_REMOVE = {"snapd", "snap-store", "firmware-updater", "desktop-security-center", "prompting-client",
                "snapd-desktop-integration"}
ICON_MAX = 200_000
FLATPAK_ID_RE = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+){2,}$")


def _desktop(path: str) -> dict:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    try:
        cp.read(path, encoding="utf-8")
        d = cp["Desktop Entry"]
        return {"name": d.get("Name", ""), "icon": d.get("Icon", ""), "nodisplay": d.get("NoDisplay", "false") == "true",
                "comment": d.get("Comment", "")}
    except (KeyError, configparser.Error, OSError, UnicodeDecodeError):
        return {}


def _icon_data(path: str) -> str | None:
    """Read an icon file into a data: URI (the UI may only load its own files)."""
    if not path or not os.path.isfile(path):
        return None
    ext = os.path.splitext(path)[1].lower()
    mime = {".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".webp": "image/webp"}.get(ext)
    try:
        if not mime:
            return None
        if os.path.getsize(path) > 60_000 and mime != "image/svg+xml":
            return _scaled_png(path)
        if os.path.getsize(path) > ICON_MAX:
            return None
        with open(path, "rb") as f:
            return f"data:{mime};base64," + base64.b64encode(f.read()).decode()
    except OSError:
        return None


def _scaled_png(path: str, size: int = 96) -> str | None:
    """Shrink big bitmap icons so they stay small to send to the UI."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, True)
        ok, data = pb.save_to_bufferv("png", [], [])
        return "data:image/png;base64," + base64.b64encode(data).decode() if ok else None
    except Exception:
        return None


def _themed_icon(name: str, roots: list[str]) -> str | None:
    for root in roots:
        for size in ("128x128", "256x256", "scalable", "96x96", "64x64", "48x48", "512x512"):
            for ext in (".png", ".svg"):
                p = os.path.join(root, "icons", "hicolor", size, "apps", name + ext)
                if os.path.isfile(p):
                    return p
    return None


def _mtime(path: str) -> float | None:
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def _last_used(data_dir: str) -> float | None:
    """Newest mtime among the app's data folder and its first-level entries."""
    newest = _mtime(data_dir)
    if newest is None:
        return None
    try:
        with os.scandir(data_dir) as it:
            for e in it:
                try:
                    newest = max(newest, e.stat(follow_symlinks=False).st_mtime)
                except OSError:
                    pass
    except OSError:
        pass
    return newest


def list_snaps(home: str) -> list[dict]:
    rc, out, _ = run(["snap", "list"])
    if rc != 0:
        return []
    installed = {}
    for line in out.splitlines()[1:]:
        p = line.split()
        if len(p) >= 3:
            installed[p[0]] = {"version": p[1], "rev": p[2]}
    apps = []
    for name, meta in installed.items():
        if name in NEVER_REMOVE:
            continue
        entries = [d for d in (_desktop(f) for f in sorted(glob.glob(os.path.join(SNAP_DESKTOP, f"{name}_*.desktop"))))
                   if d and not d.get("nodisplay")]
        if not entries:
            continue
        e = entries[0]
        size = 0
        for f in glob.glob(f"/var/lib/snapd/snaps/{name}_*.snap"):
            try:
                size += os.stat(f).st_blocks * 512
            except OSError:
                pass
        data = os.path.join(home, "snap", name)
        data_size = disk_usage(data) if os.path.isdir(data) else 0
        apps.append({
            "kind": "snap", "id": name, "name": e["name"] or name, "version": meta["version"], "comment": e["comment"],
            "icon": _icon_data(e["icon"]) if e["icon"].startswith("/") else None,
            "size": size, "data_size": data_size, "data_path": data if os.path.isdir(data) else None,
            "last_used": _last_used(data), "installation": "system",
        })
    return apps


def list_flatpaks(home: str) -> list[dict]:
    rc, out, _ = run(["flatpak", "list", "--app", "--columns=application,name,version,installation,size"])
    if rc != 0:
        return []
    roots = {"user": os.path.join(home, ".local/share/flatpak/exports/share"), "system": "/var/lib/flatpak/exports/share"}
    apps = []
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) < 5 or not FLATPAK_ID_RE.match(p[0]):
            continue
        app_id, name, version, inst, size = p[0], p[1], p[2], p[3], p[4]
        try:
            size_b = parse_size(size.replace(",", "."))
        except ValueError:
            size_b = 0
        data = os.path.join(home, ".var", "app", app_id)
        desk = _desktop(os.path.join(roots.get(inst, ""), "applications", app_id + ".desktop"))
        apps.append({
            "kind": "flatpak", "id": app_id, "name": name or app_id, "version": version, "comment": desk.get("comment", ""),
            "icon": _icon_data(_themed_icon(app_id, [roots.get(inst, ""), roots["user"], roots["system"]])),
            "size": size_b, "data_size": disk_usage(data) if os.path.isdir(data) else 0,
            "data_path": data if os.path.isdir(data) else None, "last_used": _last_used(data),
            "installation": inst if inst in ("user", "system") else "system",
        })
    return apps


def leftovers(home: str, snap_names: set[str] | None, flatpak_ids: set[str] | None) -> list[dict]:
    """Data folders of snaps / Flatpaks that are no longer installed.
    Pass None for a package system that couldn't be listed, so nothing is guessed."""
    found = []
    if snap_names is not None:
        for d in sorted(glob.glob(os.path.join(home, "snap", "*"))):
            n = os.path.basename(d)
            if os.path.isdir(d) and not os.path.islink(d) and n not in snap_names:
                found.append({"kind": "snap", "id": n, "path": d, "size": disk_usage(d), "last_used": _last_used(d)})
    if flatpak_ids is not None:
        for d in sorted(glob.glob(os.path.join(home, ".var", "app", "*"))):
            n = os.path.basename(d)
            if os.path.isdir(d) and not os.path.islink(d) and n not in flatpak_ids:
                found.append({"kind": "flatpak", "id": n, "path": d, "size": disk_usage(d), "last_used": _last_used(d)})
    return [f for f in found if f["size"] > 0]


def all_snap_names() -> set[str] | None:
    rc, out, _ = run(["snap", "list"])
    if rc != 0:
        return None
    return {line.split()[0] for line in out.splitlines()[1:] if line.split()}


def all_flatpak_ids() -> set[str] | None:
    rc, out, _ = run(["flatpak", "list", "--columns=application"])
    if rc != 0:
        return None
    return {line.strip() for line in out.splitlines() if line.strip()}
