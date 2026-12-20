"""Command-line interface.

  reclaim scan [--json]
  reclaim clean [--selected | --id ID ...] [--dry-run] [-y]

Add --home DIR to work on a test folder instead of your real home
(system items such as snaps, apt, logs and Docker are skipped then).
"""
from __future__ import annotations

import argparse
import json
import sys

from . import engine
from .model import Safety
from .util import human


def _scan(args):
    return engine.scan(args.home, sandbox=args.home is not None)


COLORS = {"apps": 117, "packages": 183, "logs": 218, "browsers": 217, "caches": 122, "projects": 222,
          "containers": 153, "emulators": 216, "personal": 252, "privacy": 147}


def print_scan(res, color: bool | None = None) -> None:
    from .model import CATEGORY_KEYS
    color = sys.stdout.isatty() if color is None else color
    key_of = {v: k for k, v in CATEGORY_KEYS.items()}
    c = (lambda code, t: f"\033[38;5;{code}m{t}\033[0m") if color else (lambda code, t: t)
    b = (lambda t: f"\033[1m{t}\033[0m") if color else (lambda t: t)
    d = (lambda t: f"\033[2m{t}\033[0m") if color else (lambda t: t)
    totals: dict[str, int] = {}
    for i in res.items:
        totals[i.category] = totals.get(i.category, 0) + i.size
    top = max(totals.values(), default=1)
    print()
    for cat, total in sorted(totals.items(), key=lambda x: -x[1]):    # the overview: one bar per category
        k = key_of.get(cat, "")
        bar = "█" * max(1, round(total / top * 30))
        print(f"  {c(COLORS.get(k, 250), bar):<{30 + (14 if color else 0)}}  {b(f'{human(total):>9}')}  {cat} {d('(' + k + ')')}")
    cat = None
    for i in res.items:
        if i.category != cat:
            cat = i.category
            print(f"\n{c(COLORS.get(key_of.get(cat, ''), 250), '●')} {b(cat)}  {d(human(totals[cat]))}")
        mark = c(122, "[x]") if i.preselect else "[ ]"
        flags = (" " + c(222, "REVIEW") if i.safety is Safety.REVIEW else "") + (" " + d("(password)") if i.needs_root else "")
        print(f" {mark} {human(i.size):>9}  {i.title}{flags}")
        if i.where:
            print(d(f"               {i.where}"))
        print(d(f"               id: {i.id}"))
    for n in res.notes:
        print(d(f"\nnote: {n}"))
    sel = sum(i.size for i in res.items if i.preselect)
    print(f"\nFound {b(human(res.total))} in {len(res.items)} items. Pre-selected [x]: {c(122, b(human(sel)))}.")
    print(d("Clean them with: reclaim clean --selected   (or --category caches, --id ID ...)"))


def cmd_scan(args) -> int:
    res = _scan(args)
    if args.json:
        json.dump({"items": [i.to_dict() for i in res.items], "notes": res.notes}, sys.stdout, indent=2)
        print()
    else:
        print_scan(res)
    return 0


def cmd_clean(args) -> int:
    res = _scan(args)
    if args.id:
        wanted = set(args.id)
        items = [i for i in res.items if i.id in wanted]
        missing = wanted - {i.id for i in items}
        if missing:
            print(f"not found (run 'reclaim scan' for ids): {', '.join(sorted(missing))}", file=sys.stderr)
            return 2
    elif args.category:
        from .model import CATEGORY_KEYS
        bad = [k for k in args.category if k not in CATEGORY_KEYS]
        if bad:
            print(f"unknown category: {', '.join(bad)} (choose from {', '.join(CATEGORY_KEYS)})", file=sys.stderr)
            return 2
        cats = {CATEGORY_KEYS[k] for k in args.category}
        items = [i for i in res.items if i.category in cats and (i.preselect or args.all)]
    elif args.selected:
        items = [i for i in res.items if i.preselect]
    else:
        print("say what to clean: --selected (the [x] items), --category NAME ... or --id ID ...", file=sys.stderr)
        return 2
    if not items:
        print("Nothing to clean.")
        return 0
    total = sum(i.size for i in items)
    print(f"Will clean {len(items)} items, about {human(total)}:")
    for i in items:
        print(f"  {human(i.size):>9}  {i.title}")
    if not args.dry_run and not args.yes:
        if input("Continue? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Cancelled.")
            return 1
    outcomes = engine.clean(items, args.home, dry_run=args.dry_run, check_guards=args.home is None)
    freed = 0
    for o in outcomes:
        if o.ok:
            freed += o.item.size
        else:
            print(f"  FAILED  {o.item.title}: {o.message}")
    print(f"{'Would free' if args.dry_run else 'Freed'} about {human(freed)}.")
    return 0 if all(o.ok for o in outcomes) else 1


def auto_clean_items(items):
    """What the scheduled clean may remove on its own: pre-selected SAFE items
    that need no password and aren't blocked (a browser open, for example).
    Never review items, project folders, personal files or system items."""
    from .model import CAT_PERSONAL, CAT_PRIVACY
    return [i for i in items if i.preselect and i.safety is Safety.SAFE and not i.needs_root and not i.blocked
            and i.category not in (CAT_PERSONAL, CAT_PRIVACY) and i.action.kind in ("empty_dirs", "delete_paths")]


def cmd_notify(args) -> int:
    """Run by the weekly systemd timer. Notifies if enough can be freed safely.
    Deletes nothing unless automatic cleaning is turned on in Settings, and then
    only regenerated caches (see auto_clean_items)."""
    import os
    import subprocess
    from . import history
    from . import settings as settings_mod
    home = os.path.abspath(args.home or os.path.expanduser("~"))
    s = settings_mod.load(home)
    res = engine.scan(args.home, sandbox=args.home is not None, settings=s)
    if s.get("auto_clean") or getattr(args, "auto_clean", False):
        todo = auto_clean_items(res.items)
        outs = engine.clean(todo, home, check_guards=args.home is None)
        freed = sum(o.item.size for o in outs if o.ok)
        if freed:
            history.add_cleanup(home, freed, [o.item.title for o in outs if o.ok], kind="auto")
            print(f"Automatically cleaned {human(freed)}.")
            _notify(f"Reclaim freed {human(freed)}", "Caches that rebuild themselves were cleaned automatically.",
                    actions=False)
        done = {o.item.id for o in outs if o.ok}
        res.items = [i for i in res.items if i.id not in done]
    safe = sum(i.size for i in res.items if i.preselect)
    if safe < s["reminder_gb"] * 1e9:
        print(f"{human(safe)} can be freed safely; below the {s['reminder_gb']} GB threshold.")
        return 0
    try:
        p = subprocess.run(["notify-send", "-a", "Reclaim", "-i", "drive-harddisk",
                            "--action=open=Open Reclaim", "--wait",
                            f"{human(safe)} can be freed safely",
                            f"Old app versions, caches and build folders are taking up space. "
                            f"Nothing has been deleted."], capture_output=True, text=True, timeout=3600)
        if p.stdout.strip() == "open":
            launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "reclaim")
            subprocess.Popen([launcher], start_new_session=True)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"couldn't show notification: {e}")
    return 0


def low_disk(free: int, total: int, pct: int) -> bool:
    return total > 0 and free / total * 100 < pct


def cmd_watch(args) -> int:
    """Run hourly by the low-space guard: warn (at most once a day) when the home drive
    drops below the threshold. Reads disk usage only; never scans or deletes."""
    import os
    import time
    from . import settings as settings_mod, storage
    home = os.path.abspath(args.home or os.path.expanduser("~"))
    s = settings_mod.load(home)
    d = next((d for d in storage.disks(home) if d["has_home"]), None)
    if not d or not low_disk(d["free"], d["total"], s["low_disk_pct"]):
        return 0
    state = os.path.join(home, ".local", "share", "reclaim", "watch.json")
    try:
        last = json.load(open(state)).get("t", 0)
    except (OSError, ValueError):
        last = 0
    if time.time() - last < 86400:
        return 0
    os.makedirs(os.path.dirname(state), exist_ok=True)
    json.dump({"t": time.time()}, open(state, "w"))
    if _notify(f"Only {human(d['free'])} left on {d['label']}",
               "Reclaim can show you what's safe to clean before you run out of space.") == "open":
        import subprocess
        subprocess.Popen([os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "reclaim")],
                         start_new_session=True)
    return 0


def _notify(title: str, body: str, actions: bool = True) -> str:
    import subprocess
    argv = ["notify-send", "-a", "Reclaim", "-i", "drive-harddisk"]
    if actions:
        argv += ["--action=open=Open Reclaim", "--wait"]
    try:
        p = subprocess.run(argv + [title, body], capture_output=True, text=True, timeout=3600)
        return p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="reclaim", description="Find and safely clean disk junk on Ubuntu.")
    ap.add_argument("--home", help="scan this folder instead of your home (test mode, skips system items)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="show what can be cleaned")
    s.add_argument("--json", action="store_true")
    c = sub.add_parser("clean", help="clean items")
    c.add_argument("--selected", action="store_true", help="clean the pre-selected [x] items")
    c.add_argument("--id", nargs="+", help="clean these item ids")
    c.add_argument("--category", nargs="+", metavar="NAME", help="clean the pre-selected items of these categories "
                   "(apps, packages, logs, browsers, caches, projects, containers, emulators, personal, privacy)")
    c.add_argument("--all", action="store_true", help="with --category: include review items too")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    n = sub.add_parser("notify", help="notify if enough can be freed (used by the weekly reminder)")
    n.add_argument("--auto-clean", action="store_true", help="also clean regenerated caches (as the setting does)")
    sub.add_parser("watch", help="warn if the home drive is low on space (used by the low-space guard)")
    args = ap.parse_args(argv)
    return {"scan": cmd_scan, "clean": cmd_clean, "notify": cmd_notify, "watch": cmd_watch}[args.cmd](args)
