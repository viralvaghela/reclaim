"""Everything the UI can ask for. UI-independent so it can be tested directly.

Each public method takes JSON-able arguments and returns JSON-able data. The
web UI calls them by name through the bridge in app.py; only names in
EXPOSED can be called.
"""
from __future__ import annotations

import os
import platform
import shutil
import socket
import threading
import time

from . import __version__, apps as apps_mod, engine, finders, history, settings as settings_mod, storage
from .model import Safety
from .util import UnsafePath, disk_usage, run

EXPOSED = {
    "info", "get_settings", "set_settings", "disks", "scan", "clean", "ignore", "unignore",
    "storage", "large_files", "duplicates", "cancel_duplicates", "trash", "show_in_files",
    "history", "set_reminder", "apps", "uninstall_app", "remove_leftovers",
    "clutter", "similar_images", "cancel_similar", "set_low_disk_alert", "save_card", "thumbnails", "startup", "set_startup", "remove_startup",
}

REMINDER_UNIT = "reclaim-reminder"
WATCH_UNIT = "reclaim-watch"


def _distro() -> str:
    try:
        for line in open("/etc/os-release"):
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.system()


class Api:
    def __init__(self, home: str | None = None, sandbox: bool = False, emit=lambda name, data: None):
        self.home = os.path.abspath(home or os.path.expanduser("~"))
        self.sandbox = sandbox
        self.emit = emit
        self._items: dict = {}
        self._dup_cancel = threading.Event()
        self._sim_cancel = threading.Event()
        self._simulated: set[tuple[str, str]] = set()   # test mode: apps "uninstalled" this session

    # ---- basics ---------------------------------------------------------------

    def info(self) -> dict:
        return {
            "version": __version__, "home": self.home, "sandbox": self.sandbox,
            "user": os.environ.get("USER", ""), "host": socket.gethostname(), "distro": _distro(),
            "reminder_available": not self.sandbox and shutil.which("systemctl") is not None,
            "scan_steps": engine.scan_steps(self.sandbox),
        }

    def get_settings(self) -> dict:
        return settings_mod.load(self.home)

    def set_settings(self, values: dict) -> dict:
        return settings_mod.save(self.home, values)

    def disks(self) -> list[dict]:
        return [{k: v for k, v in d.items() if k != "st_dev"} for d in storage.disks(self.home)]

    # ---- cleanup --------------------------------------------------------------

    def scan(self) -> dict:
        s = self.get_settings()
        res = engine.scan(self.home, sandbox=self.sandbox, settings=s,
                          on_progress=lambda d: self.emit("scan-progress", d))
        disk_list = storage.disks(self.home)
        self._items = {i.id: i for i in res.items}
        items = []
        for i in res.items:
            d = i.to_dict()
            d["disk"] = storage.disk_of(i.location, disk_list)
            items.append(d)
        home_disk = next((d for d in disk_list if d["has_home"]), disk_list[0] if disk_list else None)
        cats: dict[str, int] = {}
        for i in res.items:
            cats[i.category] = cats.get(i.category, 0) + i.size
        grew = history.growth(history.load(self.home)["snapshots"], cats)
        if home_disk:
            history.add_snapshot(self.home, home_disk["free"], home_disk["total"], res.total,
                                 sum(i.size for i in res.items if i.preselect), cats=cats)
        return {"items": items, "notes": res.notes, "scanned_at": time.time(), "growth": grew,
                "disks": [{k: v for k, v in d.items() if k != "st_dev"} for d in disk_list]}

    def clean(self, ids: list[str]) -> dict:
        items = [self._items[i] for i in ids if i in self._items]
        if not items:
            return {"outcomes": [], "freed": 0}
        outcomes = engine.clean(items, self.home, check_guards=not self.sandbox, on_outcome=lambda o: self.emit(
            "clean-progress", {"id": o.item.id, "ok": o.ok, "message": o.message}))
        freed = sum(o.item.size for o in outcomes if o.ok)
        ok_titles = [o.item.title for o in outcomes if o.ok]
        if ok_titles:
            history.add_cleanup(self.home, freed, ok_titles, kind="cleanup")
        return {"freed": freed, "outcomes": [
            {"id": o.item.id, "title": o.item.title, "ok": o.ok, "message": o.message, "size": o.item.size}
            for o in outcomes]}

    def ignore(self, item_id: str) -> dict:
        s = self.get_settings()
        return self.set_settings({"ignored": s["ignored"] + [item_id]})

    def unignore(self, item_id: str) -> dict:
        s = self.get_settings()
        return self.set_settings({"ignored": [x for x in s["ignored"] if x != item_id]})

    # ---- storage --------------------------------------------------------------

    def _inside_home(self, path: str | None) -> str:
        p = os.path.realpath(path or self.home)
        home = os.path.realpath(self.home)
        if p != home and not p.startswith(home + os.sep):
            raise ValueError("only folders inside your home folder can be explored")
        return p

    def storage(self, path: str | None = None) -> dict:
        p = self._inside_home(path)
        tree = storage.du_tree(p, depth=3)
        tree["home"] = os.path.realpath(self.home)
        return tree

    def large_files(self, min_mb: int | None = None) -> dict:
        mb = int(min_mb or self.get_settings()["large_min_mb"])
        files = storage.large_files(self.home, mb * 1024 * 1024)
        return {"files": files, "min_mb": mb, "now": time.time()}

    def duplicates(self, min_mb: float | None = None) -> dict:
        self._dup_cancel.clear()
        mb = float(self.get_settings()["dup_min_mb"] if min_mb is None else min_mb)
        return storage.find_duplicates(self.home, int(mb * 1024 * 1024),
                                       progress=lambda d: self.emit("dup-progress", d),
                                       cancelled=self._dup_cancel.is_set)

    def cancel_duplicates(self) -> bool:
        self._dup_cancel.set()
        return True

    # ---- clutter & similar images ------------------------------------------------

    def clutter(self) -> dict:
        excludes = tuple(os.path.abspath(e) for e in self.get_settings()["excludes"])
        ex = lambda p: any(p == e or p.startswith(e + os.sep) for e in excludes)  # noqa: E731
        res = finders.find_clutter(self.home, excluded=ex)
        self._clutter = {x["path"] for k in ("empty_dirs", "empty_files", "broken_links") for x in res[k]}
        return res

    def similar_images(self, similarity: str = "medium") -> dict:
        self._sim_cancel.clear()
        res = finders.find_similar_images(self.home, similarity, progress=lambda d: self.emit("sim-progress", d),
                                          cancelled=self._sim_cancel.is_set)
        self._similar = {f["path"] for g in res["groups"] for f in g["files"]}
        return res

    def cancel_similar(self) -> bool:
        self._sim_cancel.set()
        return True

    def thumbnails(self, paths: list[str], size: int = 200) -> dict:
        """Previews for images found by similar_images (only those)."""
        known = getattr(self, "_similar", set())
        size = max(48, min(int(size), 480))
        return {p: finders.thumbnail(p, size) for p in paths[:60] if p in known}

    def trash(self, paths: list[str], kind: str = "trash") -> dict:
        results, freed, names = [], 0, []
        for p in paths:
            try:
                size = disk_usage(p)
                storage.trash(p, self.home)
                results.append({"path": p, "ok": True})
                freed += size
                names.append(os.path.basename(p))
            except (OSError, ValueError, UnsafePath) as e:
                results.append({"path": p, "ok": False, "message": str(e)})
        if names:
            history.add_cleanup(self.home, freed, names, kind=kind if kind in (
                "large", "duplicates", "storage", "apps", "similar", "clutter") else "trash")
        return {"results": results, "moved": freed}

    def show_in_files(self, path: str) -> bool:
        p = self._inside_home(path)
        try:
            from gi.repository import Gio, GLib
            uri = Gio.File.new_for_path(p).get_uri()
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call_sync("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                          "org.freedesktop.FileManager1", "ShowItems",
                          GLib.Variant("(ass)", ([uri], "")), None, Gio.DBusCallFlags.NONE, 3000, None)
            return True
        except Exception:
            target = p if os.path.isdir(p) else os.path.dirname(p)
            return run(["gio", "open", target])[0] == 0

    # ---- apps ---------------------------------------------------------------------

    def apps(self) -> dict:
        found = (apps_mod.list_snaps(self.home) + apps_mod.list_flatpaks(self.home)
                 + apps_mod.list_apt_apps(self.home) + apps_mod.list_appimages(self.home))
        found = [a for a in found if (a["kind"], a["id"]) not in self._simulated]
        self._apps = {(a["kind"], a["id"]): a for a in found}
        left = apps_mod.leftovers(self.home, apps_mod.all_snap_names(), apps_mod.all_flatpak_ids())
        self._leftovers = {l["path"]: l for l in left}
        return {"apps": sorted(found, key=lambda a: -(a["size"] + a["data_size"])),
                "leftovers": sorted(left, key=lambda l: -l["size"]), "can_uninstall": not self.sandbox,
                "now": time.time()}

    def uninstall_app(self, kind: str, app_id: str, remove_data: bool = False) -> dict:
        app = getattr(self, "_apps", {}).get((kind, app_id))
        if not app:
            raise ValueError("unknown app; refresh the list")
        if kind == "appimage":  # a file in your home folder: it goes to the Trash (allowed in test mode)
            storage.trash(app["path"], self.home)
            for f in app.get("integrations", []):
                if os.path.isfile(f):
                    storage.trash(f, self.home)
            history.add_cleanup(self.home, app["size"], [app["name"]], kind="apps")
            return {"freed": app["size"], "message": f"Moved {app['name']} to the Trash"}
        if self.sandbox:
            return self._simulate_uninstall(app)
        if kind == "apt":
            if app.get("protected"):
                raise ValueError(app.get("protected_why") or "this app is part of the system")
            out = engine._clean_root([_RootItem({"op": "apt_remove_app", "name": app_id})])[0]
            if not out.ok:
                raise RuntimeError(out.message)
        elif kind == "snap":
            out = engine._clean_root([_RootItem({"op": "snap_remove_app", "name": app_id})])[0]
            if not out.ok:
                raise RuntimeError(out.message)
        elif kind == "flatpak":
            rc, o, err = run(["flatpak", "uninstall", f"--{app['installation']}", "-y", "--noninteractive", app_id], timeout=900)
            if rc != 0:
                raise RuntimeError((err or o).strip()[-300:] or "flatpak uninstall failed")
        else:
            raise ValueError("unknown app type")
        freed, data_note = app["size"], ""
        if remove_data and app.get("data_path") and os.path.exists(app["data_path"]):
            storage.trash(app["data_path"], self.home)
            freed += app["data_size"]
            data_note = " and its data (moved to Trash)"
        history.add_cleanup(self.home, freed, [app["name"]], kind="apps")
        return {"freed": freed, "message": f"Removed {app['name']}{data_note}"}

    def _simulate_uninstall(self, app: dict) -> dict:
        """Test mode: the app list is the real system's, so nothing is removed.
        Run the same checks a real uninstall would (apt's own dry run for apt
        apps), then pretend it worked and hide the app until the next start."""
        from . import helper, parsers as P
        kind, app_id = app["kind"], app["id"]
        try:
            if kind == "apt":
                if app.get("protected"):
                    raise ValueError(app.get("protected_why") or "this app is part of the system")
                if run(["dpkg", "--audit"])[1].strip():
                    raise ValueError("a previous install didn't finish. Run 'sudo dpkg --configure -a' first.")
                _, files, _ = run(["dpkg-query", "-L", app_id])
                owns = any(f.startswith("/usr/share/applications/") and f.endswith(".desktop") for f in files.splitlines())
                _, meta, _ = run(["dpkg-query", "-W", "-f", "${Priority}\t${Essential}", app_id])
                meta = meta.split("\t")
                rc, out, err = run(["apt-get", "-s", "remove", app_id], timeout=120)
                if rc != 0:
                    raise ValueError((err or out).strip()[-300:] or "apt's dry run failed")
                helper.validate_apt_app_removal(app_id, P.parse_apt_simulation(out)["remove"], owns,
                                                meta[0] if meta else "", meta[1] if len(meta) > 1 else "")
            elif kind == "snap":
                import glob
                installed = run(["snap", "list", app_id])[0] == 0
                helper.validate_snap_app_removal(app_id, installed, bool(glob.glob(
                    f"/var/lib/snapd/desktop/applications/{app_id}_*.desktop")))
            elif kind == "flatpak":
                if run(["flatpak", "info", f"--{app['installation']}", app_id])[0] != 0:
                    raise ValueError(f"{app_id} is not installed")
            else:
                raise ValueError("unknown app type")
        except helper.Refused as e:
            raise ValueError(f"Reclaim would refuse: {e}") from e
        self._simulated.add((kind, app_id))
        return {"freed": app["size"], "simulated": True,
                "message": f"Simulated: {app['name']} would be uninstalled. Test mode, nothing was removed"}

    def remove_leftovers(self, paths: list[str]) -> dict:
        known = getattr(self, "_leftovers", {})
        unknown = [p for p in paths if p not in known]
        if unknown:
            raise ValueError("refresh the list first")
        return self.trash(paths, kind="apps")

    def save_card(self, data: str) -> dict:
        """Save a share card (a PNG drawn by the page) to ~/Pictures and return its path."""
        import base64
        import re
        m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", data or "")
        if not m or len(data) > 8_000_000:
            raise ValueError("not a PNG image")
        png = base64.b64decode(m.group(1))
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("not a PNG image")
        folder = os.path.join(self.home, "Pictures")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, time.strftime("Reclaim-%Y-%m-%d-%H%M%S.png"))
        with open(path, "wb") as f:
            f.write(png)
        return {"path": path}

    # ---- startup apps ---------------------------------------------------------------

    def startup(self) -> dict:
        return {"entries": apps_mod.list_autostart(self.home)}

    def set_startup(self, file: str, enabled: bool) -> dict:
        apps_mod.set_autostart(self.home, file, bool(enabled))
        return self.startup()

    def remove_startup(self, file: str) -> dict:
        """Remove one of your own startup entries (to the Trash). System entries can only be turned off."""
        name = apps_mod._safe_name(file)
        p = os.path.join(self.home, ".config", "autostart", name)
        if not os.path.isfile(p) or os.path.isfile(os.path.join(apps_mod.SYSTEM_AUTOSTART, name)):
            raise ValueError("only your own startup entries can be removed; turn system ones off instead")
        storage.trash(p, self.home)
        return self.startup()

    # ---- history & reminders ----------------------------------------------------

    def history(self) -> dict:
        return history.load(self.home)

    def _timer(self, unit: str, desc: str, calendar: str, command: str, enabled: bool) -> None:
        if self.sandbox:
            raise ValueError("schedules are disabled in test mode")
        unit_dir = os.path.join(self.home, ".config", "systemd", "user")
        launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "reclaim")
        if enabled:
            os.makedirs(unit_dir, exist_ok=True)
            with open(os.path.join(unit_dir, unit + ".service"), "w") as f:
                f.write(f"[Unit]\nDescription={desc}\n\n[Service]\nType=oneshot\nExecStart={launcher} {command}\n")
            with open(os.path.join(unit_dir, unit + ".timer"), "w") as f:
                f.write(f"[Unit]\nDescription={desc}\n\n[Timer]\nOnCalendar={calendar}\nPersistent=true\n"
                        "RandomizedDelaySec=5m\n\n[Install]\nWantedBy=timers.target\n")
            run(["systemctl", "--user", "daemon-reload"])
            rc, _, err = run(["systemctl", "--user", "enable", "--now", unit + ".timer"])
            if rc != 0:
                raise RuntimeError(err.strip() or f"couldn't enable {unit}")
        else:
            run(["systemctl", "--user", "disable", "--now", unit + ".timer"])

    def set_reminder(self, enabled: bool) -> dict:
        self._timer(REMINDER_UNIT, "Weekly Reclaim disk space check", "weekly", "notify", enabled)
        return self.set_settings({"reminder": enabled})

    def set_low_disk_alert(self, enabled: bool) -> dict:
        self._timer(WATCH_UNIT, "Reclaim low disk space guard", "hourly", "watch", enabled)
        return self.set_settings({"low_disk_alert": enabled})

    # ---- dispatch ---------------------------------------------------------------

    def call(self, method: str, params: dict | None):
        if method not in EXPOSED:
            raise ValueError(f"unknown method {method}")
        return getattr(self, method)(**(params or {}))


class _RootItem:
    """Minimal stand-in so engine._clean_root can run a single helper operation."""
    def __init__(self, op: dict):
        from .model import Action
        self.action = Action("root", root_op=op)
        self.title = op.get("name", "")


__all__ = ["Api", "EXPOSED", "Safety"]
