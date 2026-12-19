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

from . import __version__, apps as apps_mod, engine, history, settings as settings_mod, storage
from .model import Safety
from .util import UnsafePath, disk_usage, run

EXPOSED = {
    "info", "get_settings", "set_settings", "disks", "scan", "clean", "ignore", "unignore",
    "storage", "large_files", "duplicates", "cancel_duplicates", "trash", "show_in_files",
    "history", "set_reminder", "apps", "uninstall_app", "remove_leftovers",
}

REMINDER_UNIT = "reclaim-reminder"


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

    # ---- basics ---------------------------------------------------------------

    def info(self) -> dict:
        return {
            "version": __version__, "home": self.home, "sandbox": self.sandbox,
            "user": os.environ.get("USER", ""), "host": socket.gethostname(), "distro": _distro(),
            "reminder_available": not self.sandbox and shutil.which("systemctl") is not None,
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
        if home_disk:
            history.add_snapshot(self.home, home_disk["free"], home_disk["total"], res.total,
                                 sum(i.size for i in res.items if i.preselect))
        return {"items": items, "notes": res.notes, "scanned_at": time.time(),
                "disks": [{k: v for k, v in d.items() if k != "st_dev"} for d in disk_list]}

    def clean(self, ids: list[str]) -> dict:
        items = [self._items[i] for i in ids if i in self._items]
        if not items:
            return {"outcomes": [], "freed": 0}
        outcomes = engine.clean(items, self.home, on_outcome=lambda o: self.emit(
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
            history.add_cleanup(self.home, freed, names, kind=kind if kind in ("large", "duplicates", "storage", "apps") else "trash")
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
        snaps, flats = apps_mod.list_snaps(self.home), apps_mod.list_flatpaks(self.home)
        self._apps = {(a["kind"], a["id"]): a for a in snaps + flats}
        left = apps_mod.leftovers(self.home, apps_mod.all_snap_names(), apps_mod.all_flatpak_ids())
        self._leftovers = {l["path"]: l for l in left}
        return {"apps": sorted(snaps + flats, key=lambda a: -(a["size"] + a["data_size"])),
                "leftovers": sorted(left, key=lambda l: -l["size"]), "can_uninstall": not self.sandbox,
                "now": time.time()}

    def uninstall_app(self, kind: str, app_id: str, remove_data: bool = False) -> dict:
        if self.sandbox:
            raise ValueError("uninstalling is disabled in test mode")
        app = getattr(self, "_apps", {}).get((kind, app_id))
        if not app:
            raise ValueError("unknown app; refresh the list")
        if kind == "snap":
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

    def remove_leftovers(self, paths: list[str]) -> dict:
        known = getattr(self, "_leftovers", {})
        unknown = [p for p in paths if p not in known]
        if unknown:
            raise ValueError("refresh the list first")
        return self.trash(paths, kind="apps")

    # ---- history & reminders ----------------------------------------------------

    def history(self) -> dict:
        return history.load(self.home)

    def set_reminder(self, enabled: bool) -> dict:
        if self.sandbox:
            raise ValueError("reminders are disabled in test mode")
        unit_dir = os.path.join(self.home, ".config", "systemd", "user")
        launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "reclaim")
        if enabled:
            os.makedirs(unit_dir, exist_ok=True)
            with open(os.path.join(unit_dir, REMINDER_UNIT + ".service"), "w") as f:
                f.write(f"[Unit]\nDescription=Reclaim disk space reminder\n\n[Service]\nType=oneshot\n"
                        f"ExecStart={launcher} notify\n")
            with open(os.path.join(unit_dir, REMINDER_UNIT + ".timer"), "w") as f:
                f.write("[Unit]\nDescription=Weekly Reclaim disk space check\n\n[Timer]\n"
                        "OnCalendar=weekly\nPersistent=true\nRandomizedDelaySec=1h\n\n"
                        "[Install]\nWantedBy=timers.target\n")
            run(["systemctl", "--user", "daemon-reload"])
            rc, _, err = run(["systemctl", "--user", "enable", "--now", REMINDER_UNIT + ".timer"])
        else:
            rc, _, err = run(["systemctl", "--user", "disable", "--now", REMINDER_UNIT + ".timer"])
        if rc != 0 and enabled:
            raise RuntimeError(err.strip() or "couldn't enable the reminder")
        return self.set_settings({"reminder": enabled})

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
