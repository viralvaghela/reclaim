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


# ---- apt apps -------------------------------------------------------------------------

APT_DESKTOP = "/usr/share/applications"
# Never offered for removal, whatever apt says: the desktop itself and package tools.
APT_PROTECTED = {
    "gnome-shell", "gdm3", "nautilus", "gnome-control-center", "gnome-terminal", "ptyxis", "gnome-session",
    "gnome-settings-daemon", "apt", "dpkg", "snapd", "systemd", "network-manager", "ubuntu-session",
    "software-properties-gtk", "update-manager", "update-notifier", "yelp", "gnome-software", "plasma-desktop",
    "dolphin", "konsole", "systemsettings", "xfce4-session", "thunar", "xfce4-terminal", "cinnamon", "nemo",
    "mate-session-manager", "caja", "polkitd", "pkexec", "sudo", "gnome-keyring", "seahorse", "xdg-utils",
    "gnome-disk-utility", "gnome-system-monitor", "ubuntu-advantage-tools", "ubuntu-pro-client", "gnome-text-editor",
}
_META_RE = re.compile(r"^(ubuntu|kubuntu|xubuntu|lubuntu|ubuntu-mate|ubuntucinnamon|ubuntustudio|ubuntu-budgie|"
                      r"edubuntu|pop|elementary|linuxmint|mint)-desktop(-minimal)?$|^(gnome|kde-plasma|task-.+)-desktop$")


def _dep_names(field: str) -> set[str]:
    out = set()
    for alt in field.split(","):
        for p in alt.split("|"):
            n = p.strip().split(" ")[0].split(":")[0]
            if n:
                out.add(n)
    return out


def _apt_desktop_packages() -> dict[str, list[str]]:
    files = sorted(glob.glob(os.path.join(APT_DESKTOP, "*.desktop")))
    if not files:
        return {}
    rc, out, _ = run(["dpkg-query", "-S", *files], timeout=60)
    owners: dict[str, list[str]] = {}
    for line in out.splitlines():
        pkgs, _, path = line.partition(": ")
        if path.strip() in files and "," not in pkgs and " " not in pkgs.strip():
            owners.setdefault(pkgs.strip().split(":")[0], []).append(path.strip())
    return owners


def _icon_file(name: str) -> str | None:
    if not name:
        return None
    if name.startswith("/"):
        return name if os.path.isfile(name) else None
    p = _themed_icon(name, ["/usr/share"])
    if p:
        return p
    for ext in (".png", ".svg", ".xpm"):
        q = os.path.join("/usr/share/pixmaps", name + ext)
        if os.path.isfile(q):
            return q
    return None


def _exec_path(desktop_file: str) -> str | None:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    try:
        cp.read(desktop_file, encoding="utf-8")
        cmd = cp["Desktop Entry"].get("Exec", "").split()
    except (KeyError, configparser.Error, OSError, UnicodeDecodeError):
        return None
    for tok in cmd:
        if tok == "env" or "=" in tok:
            continue
        import shutil as _sh
        return _sh.which(tok) or (tok if tok.startswith("/") and os.path.exists(tok) else None)
    return None


def list_apt_apps(home: str) -> list[dict]:
    """Desktop apps installed with apt. Those the desktop needs (dependencies of
    the installed *-desktop metapackage, required/important packages) are
    listed as protected."""
    owners = _apt_desktop_packages()
    if not owners:
        return []
    fmt = "${binary:Package}\t${Version}\t${Installed-Size}\t${Priority}\t${Essential}\t${db:Status-Abbrev}\n"
    _, out, _ = run(["dpkg-query", "-W", "-f", fmt, *owners], timeout=60)
    meta: dict[str, tuple] = {}
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) >= 6 and p[5].strip() == "ii":
            meta[p[0].split(":")[0]] = (p[1], int(p[2]) * 1024 if p[2].isdigit() else 0, p[3], p[4])
    # what the installed desktop metapackages pull in
    _, allpk, _ = run(["dpkg-query", "-W", "-f", "${binary:Package}\t${db:Status-Abbrev}\t${Depends}, ${Recommends}\n"],
                      timeout=60)
    desktop_deps: set[str] = set()
    for line in allpk.splitlines():
        p = line.split("\t")
        if len(p) >= 3 and p[1].strip() == "ii" and _META_RE.match(p[0].split(":")[0]):
            desktop_deps |= _dep_names(p[2])
    apps = []
    for pkg, files in owners.items():
        if pkg not in meta:
            continue
        entries = [(f, d) for f, d in ((f, _desktop(f)) for f in files) if d and not d.get("nodisplay") and d.get("name")]
        if not entries:
            continue
        f, e = entries[0]
        version, size, priority, essential = meta[pkg]
        protected = (pkg in APT_PROTECTED or pkg in desktop_deps or priority in ("required", "important")
                     or essential == "yes")
        exe = _exec_path(f)
        last = None
        if exe:
            try:
                last = os.stat(exe).st_atime
            except OSError:
                pass
        apps.append({
            "kind": "apt", "id": pkg, "name": e["name"], "version": version, "comment": e["comment"],
            "icon": _icon_data(_icon_file(e["icon"])), "size": size, "data_size": 0, "data_path": None,
            "last_used": last, "installation": "system", "protected": protected,
            "protected_why": "Part of your desktop: removing it could take other parts of the system with it."
            if protected else "",
        })
    return apps


# ---- AppImages -------------------------------------------------------------------------------

APPIMAGE_DIRS = ("Applications", "AppImages", "Apps", ".local/bin", "bin", "opt", "Downloads", "Desktop", "")


def _appimage_name(filename: str) -> str:
    stem = re.sub(r"\.appimage$", "", filename, flags=re.I)
    stem = re.sub(r"[-_ ](x86[-_]64|amd64|aarch64|arm64|linux|x64)\b.*$", "", stem, flags=re.I)
    stem = re.sub(r"[-_ ]v?\d+(\.\d+)+.*$", "", stem)
    return stem.replace("_", " ").replace("-", " ").strip() or filename


def _appimage_integrations(home: str, path: str) -> list[tuple[str, dict]]:
    out = []
    for f in glob.glob(os.path.join(home, ".local/share/applications/*.desktop")):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        if path in text:
            out.append((f, _desktop(f)))
    return out


def list_appimages(home: str) -> list[dict]:
    apps, seen = [], set()
    for rel in APPIMAGE_DIRS:
        d = os.path.join(home, rel) if rel else home
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            if not e.name.lower().endswith(".appimage") or not e.is_file(follow_symlinks=False):
                continue
            real = os.path.realpath(e.path)
            if real in seen:
                continue
            seen.add(real)
            st = e.stat(follow_symlinks=False)
            integ = _appimage_integrations(home, e.path)
            desk = integ[0][1] if integ else {}
            apps.append({
                "kind": "appimage", "id": e.path, "name": desk.get("name") or _appimage_name(e.name),
                "version": "", "comment": desk.get("comment", ""),
                "icon": _icon_data(desk.get("icon", "")) if desk.get("icon", "").startswith("/") else None,
                "size": st.st_blocks * 512, "data_size": 0, "data_path": None,
                "last_used": max(st.st_atime, st.st_mtime), "installation": "user", "path": e.path,
                "integrations": [f for f, _ in integ],
            })
    return apps


# ---- startup apps (XDG autostart) ---------------------------------------------------------------

SYSTEM_AUTOSTART = "/etc/xdg/autostart"


def _desktops() -> set[str]:
    return {d.strip().lower() for d in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if d.strip()}


def _read_entry(path: str) -> dict | None:
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
        return dict(cp["Desktop Entry"])
    except (KeyError, configparser.Error, OSError, UnicodeDecodeError):
        return None


def _applies(entry: dict, desktops: set[str]) -> bool:
    only = {x.strip().lower() for x in entry.get("OnlyShowIn", "").split(";") if x.strip()}
    nots = {x.strip().lower() for x in entry.get("NotShowIn", "").split(";") if x.strip()}
    if desktops and only and not (only & desktops):
        return False
    return not (desktops and nots & desktops)


def _enabled(entry: dict) -> bool:
    return entry.get("Hidden", "false").lower() != "true" and \
        entry.get("X-GNOME-Autostart-enabled", "true").lower() != "false"


def list_autostart(home: str, system_dir: str = SYSTEM_AUTOSTART) -> list[dict]:
    user_dir = os.path.join(home, ".config", "autostart")
    desktops = _desktops()
    files: dict[str, dict] = {}
    for src, d in (("system", system_dir), ("user", user_dir)):
        for f in sorted(glob.glob(os.path.join(d, "*.desktop"))):
            e = _read_entry(f)
            if e is None:
                continue
            name = os.path.basename(f)
            prev = files.get(name)
            files[name] = {"file": name, "entry": e, "source": "override" if prev and src == "user" else src,
                           "path": f, "system_entry": prev["entry"] if prev else None}
    out = []
    for name, x in sorted(files.items()):
        e = x["entry"]
        shown = x["system_entry"] or e
        if not _applies(shown, desktops) or e.get("Type", "Application") != "Application":
            continue
        out.append({
            "file": name, "name": e.get("Name") or shown.get("Name") or name[:-8],
            "comment": e.get("Comment") or shown.get("Comment", ""), "exec": e.get("Exec") or shown.get("Exec", ""),
            "icon": _icon_data(_icon_file(e.get("Icon") or shown.get("Icon", ""))),
            "enabled": _enabled(e), "source": x["source"],
            "system": x["source"] in ("system", "override"),
            "hidden_entry": (shown.get("NoDisplay", "false").lower() == "true"
                             or "X-GNOME-AutoRestart" in shown or "X-GNOME-Autostart-Phase" in shown),
        })
    return out


_AUTOSTART_KEYS = ("Hidden", "X-GNOME-Autostart-enabled", "X-Reclaim-Override")


def _rewrite(text: str, add: dict[str, str]) -> str:
    """Drop our keys from [Desktop Entry] and add `add` right after its header."""
    lines, out, in_main = text.splitlines(), [], False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_main = s == "[Desktop Entry]"
            out.append(line)
            if in_main:
                out += [f"{k}={v}" for k, v in add.items()]
            continue
        if in_main and s.split("=", 1)[0].strip() in _AUTOSTART_KEYS:
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def _safe_name(name: str) -> str:
    if not isinstance(name, str) or "/" in name or name.startswith(".") or not name.endswith(".desktop") or len(name) > 200:
        raise ValueError("bad startup entry name")
    return name


def set_autostart(home: str, name: str, enabled: bool, system_dir: str = SYSTEM_AUTOSTART) -> None:
    """Turn a startup app on or off the way desktops expect: through a file in
    ~/.config/autostart (system entries get a per-user override; the system
    file is never changed)."""
    name = _safe_name(name)
    user_dir = os.path.join(home, ".config", "autostart")
    user_f, sys_f = os.path.join(user_dir, name), os.path.join(system_dir, name)
    if os.path.islink(user_f):
        raise ValueError("this startup entry is a link; change it in its own settings")
    if os.path.isfile(user_f):
        with open(user_f, encoding="utf-8", errors="replace") as f:
            text = f.read()
        if enabled and "X-Reclaim-Override=true" in text and os.path.isfile(sys_f):
            os.unlink(user_f)  # our override of a system entry: just remove it
            return
        new = _rewrite(text, {} if enabled else {"Hidden": "true", "X-GNOME-Autostart-enabled": "false"})
    elif os.path.isfile(sys_f):
        if enabled:
            return
        with open(sys_f, encoding="utf-8", errors="replace") as f:
            new = _rewrite(f.read(), {"Hidden": "true", "X-GNOME-Autostart-enabled": "false",
                                      "X-Reclaim-Override": "true"})
    else:
        raise ValueError("no such startup entry")
    os.makedirs(user_dir, exist_ok=True)
    tmp = user_f + ".reclaim-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new)
    os.replace(tmp, user_f)
