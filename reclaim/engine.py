"""Runs scanners and carries out cleanup."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .model import CATEGORY_ORDER, Context, Item, ScanResult
from . import userops
from .scanners import browsers, system, user
from .util import UnsafePath, empty_dir, guard_running, remove, run, running_processes

MIN_SIZE = 1024 * 1024  # don't bother listing anything under 1 MiB

HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "helper.py")
# Installed from the .deb: a root-owned helper with its own polkit action (a clearer password prompt).
INSTALLED_HELPER = "/usr/libexec/reclaim/reclaim-helper"
INSTALLED_ROOT = "/usr/lib/reclaim/"


def helper_argv() -> list[str]:
    if os.path.abspath(__file__).startswith(INSTALLED_ROOT) and os.path.exists(INSTALLED_HELPER):
        return ["pkexec", INSTALLED_HELPER]
    return ["pkexec", SYSTEM_PYTHON, "-I", HELPER]
SYSTEM_PYTHON = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable


def scanner_list(sandbox: bool = False) -> list:
    scanners = [s for s in user.SCANNERS + browsers.SCANNERS if not (sandbox and s is user.scan_docker)]
    return scanners if sandbox else system.SCANNERS + scanners


def scan_steps(sandbox: bool = False) -> list[str]:
    return [s.__name__.removeprefix("scan_") for s in scanner_list(sandbox)]


def default_home() -> str:
    return os.path.expanduser("~")


def scan(home: str | None = None, sandbox: bool = False, settings: dict | None = None,
         on_progress=None) -> ScanResult:
    """Scan everything. With sandbox=True only the given home folder is scanned
    (no snaps, apt, logs or Docker): used for testing on fake data.
    settings: stale_days, avd_stale_days, excludes (paths), ignored (item ids)."""
    home = os.path.abspath(home or default_home())
    settings = settings or {}
    ctx = Context(home=home, stale_days=int(settings.get("stale_days", 30)),
                  avd_stale_days=int(settings.get("avd_stale_days", 90)),
                  excludes=tuple(os.path.abspath(os.path.expanduser(e)) for e in settings.get("excludes", [])),
                  sandbox=sandbox)
    ignored = set(settings.get("ignored", []))
    scanners = scanner_list(sandbox)
    procs = None if sandbox else running_processes()
    result = ScanResult()
    with ThreadPoolExecutor(max_workers=len(scanners)) as ex:
        futures = [(s, ex.submit(s, ctx)) for s in scanners]
        for n, (s, f) in enumerate(futures, 1):
            try:
                items, notes = f.result()
            except Exception as e:  # one broken scanner shouldn't stop the rest
                result.notes.append(f"{s.__name__} failed: {e}")
                continue
            for i in items:
                if not i.location:
                    i.location = i.action.paths[0] if i.action.paths else home
                if (i.size < MIN_SIZE and not (i.always_show and i.size > 0)) or i.id in ignored \
                        or any(ctx.excluded(p) for p in i.action.paths):
                    continue
                # Test mode works on fake profiles: the real running browser doesn't matter there.
                if procs is not None and i.action.guard and guard_running(i.action.guard, procs):
                    i.blocked = f"{i.action.guard.get('app', 'The app')} is open. Close it to clean this."
                    i.preselect = False
                result.items.append(i)
            result.notes += notes
            if on_progress:
                on_progress({"done": n, "total": len(futures), "step": s.__name__.removeprefix("scan_")})
    order = {c: n for n, c in enumerate(CATEGORY_ORDER)}
    result.items.sort(key=lambda i: (order.get(i.category, 99), -i.size))
    return result


@dataclass
class Outcome:
    item: Item
    ok: bool
    message: str = ""


def _clean_user(item: Item, home: str, check_guards: bool = True) -> Outcome:
    a = item.action
    if check_guards and a.guard and guard_running(a.guard):
        return Outcome(item, False, f"Close {a.guard.get('app', 'the app')} first, then try again.")
    try:
        if a.kind == "delete_paths":
            for p in a.paths:
                if os.path.lexists(p):
                    remove(p, home)
        elif a.kind == "empty_dirs":
            for p in a.paths:
                empty_dir(p, home)
        elif a.kind == "user_op":
            msg = userops.run(a.op or {}, home)
            return Outcome(item, True, msg)
        elif a.kind == "other_trash":
            for p in a.paths:
                userops.empty_other_trash(p)
        elif a.kind == "trash_paths":
            from .storage import trash
            for p in a.paths:
                if os.path.lexists(p):
                    trash(p, home)
        elif a.kind == "command":
            rc, out, err = run(a.argv, timeout=1800)
            if rc != 0:
                return Outcome(item, False, (err or out).strip()[-300:] or f"exit code {rc}")
        else:
            return Outcome(item, False, f"unknown action {a.kind}")
    except (UnsafePath, userops.Refused) as e:
        return Outcome(item, False, f"refused: {e}")
    except OSError as e:
        return Outcome(item, False, str(e))
    return Outcome(item, True)


def _clean_root(items: list[Item]) -> list[Outcome]:
    """All root operations go through one pkexec call, so one password prompt."""
    ops = [i.action.root_op for i in items]
    try:
        p = subprocess.run(helper_argv(), input=json.dumps(ops),
                           capture_output=True, text=True, timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return [Outcome(i, False, str(e)) for i in items]
    if p.returncode in (126, 127):
        return [Outcome(i, False, "password prompt was cancelled") for i in items]
    try:
        results = json.loads(p.stdout)
        return [Outcome(i, r["ok"], r.get("msg", "")) for i, r in zip(items, results, strict=True)]
    except (ValueError, KeyError, TypeError):
        msg = (p.stderr or p.stdout).strip()[-300:] or f"helper exit code {p.returncode}"
        return [Outcome(i, False, msg) for i in items]


def clean(items: list[Item], home: str | None = None, dry_run: bool = False,
          on_outcome=None, check_guards: bool = True) -> list[Outcome]:
    """check_guards=False skips the "is the browser open?" check (test mode)."""
    home = os.path.abspath(home or default_home())
    if dry_run:
        return [Outcome(i, True, "dry run") for i in items]
    report = on_outcome or (lambda o: None)
    outcomes = []
    for i in items:
        if not i.needs_root:
            outcomes.append(_clean_user(i, home, check_guards))
            report(outcomes[-1])
    root_items = [i for i in items if i.needs_root]
    if root_items:
        for o in _clean_root(root_items):
            outcomes.append(o)
            report(o)
    return outcomes
