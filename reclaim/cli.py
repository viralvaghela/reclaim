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


def print_scan(res) -> None:
    cat = None
    for i in res.items:
        if i.category != cat:
            cat = i.category
            total = sum(x.size for x in res.items if x.category == cat)
            print(f"\n== {cat}  ({human(total)})")
        mark = "[x]" if i.preselect else "[ ]"
        flags = (" REVIEW" if i.safety is Safety.REVIEW else "") + (" (password)" if i.needs_root else "")
        print(f" {mark} {human(i.size):>9}  {i.title}{flags}")
        if i.where:
            print(f"               {i.where}")
        print(f"               id: {i.id}")
    for n in res.notes:
        print(f"\nnote: {n}")
    sel = sum(i.size for i in res.items if i.preselect)
    print(f"\nFound {human(res.total)} in {len(res.items)} items. "
          f"Pre-selected [x]: {human(sel)}.")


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
    elif args.selected:
        items = [i for i in res.items if i.preselect]
    else:
        print("say what to clean: --selected (the [x] items) or --id ID ...", file=sys.stderr)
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
    outcomes = engine.clean(items, args.home, dry_run=args.dry_run)
    freed = 0
    for o in outcomes:
        if o.ok:
            freed += o.item.size
        else:
            print(f"  FAILED  {o.item.title}: {o.message}")
    print(f"{'Would free' if args.dry_run else 'Freed'} about {human(freed)}.")
    return 0 if all(o.ok for o in outcomes) else 1


def cmd_notify(args) -> int:
    """Run by the weekly systemd timer: notify if enough can be freed safely. Never deletes."""
    import os
    import subprocess
    from . import settings as settings_mod
    home = os.path.abspath(args.home or os.path.expanduser("~"))
    s = settings_mod.load(home)
    res = engine.scan(args.home, sandbox=args.home is not None, settings=s)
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="reclaim", description="Find and safely clean disk junk on Ubuntu.")
    ap.add_argument("--home", help="scan this folder instead of your home (test mode, skips system items)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="show what can be cleaned")
    s.add_argument("--json", action="store_true")
    c = sub.add_parser("clean", help="clean items")
    c.add_argument("--selected", action="store_true", help="clean the pre-selected [x] items")
    c.add_argument("--id", nargs="+", help="clean these item ids")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    sub.add_parser("notify", help="notify if enough can be freed (used by the weekly reminder)")
    args = ap.parse_args(argv)
    return {"scan": cmd_scan, "clean": cmd_clean, "notify": cmd_notify}[args.cmd](args)
