"""Free-space snapshots and cleanup log, in ~/.local/share/reclaim/history.json."""
from __future__ import annotations

import json
import os
import threading
import time

MAX_SNAPSHOTS = 500
MAX_CLEANUPS = 300
_lock = threading.Lock()


def path(home: str) -> str:
    return os.path.join(home, ".local", "share", "reclaim", "history.json")


def load(home: str) -> dict:
    try:
        with open(path(home)) as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {"snapshots": list(data.get("snapshots", [])), "cleanups": list(data.get("cleanups", []))}
    except (OSError, ValueError):
        pass
    return {"snapshots": [], "cleanups": []}


def _save(home: str, data: dict) -> None:
    p = path(home)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, p)


def add_snapshot(home: str, free: int, total: int, reclaimable: int, safe: int, now: float | None = None,
                 cats: dict | None = None) -> None:
    """One point per hour at most: a newer scan within the hour replaces the last point."""
    now = now or time.time()
    snap = {"t": int(now), "free": int(free), "total": int(total),
            "reclaimable": int(reclaimable), "safe": int(safe)}
    if cats:
        snap["cats"] = {k: int(v) for k, v in cats.items()}
    with _lock:
        data = load(home)
        s = data["snapshots"]
        if s and now - s[-1].get("t", 0) < 3600:
            s[-1] = snap
        else:
            s.append(snap)
        data["snapshots"] = s[-MAX_SNAPSHOTS:]
        _save(home, data)


def add_cleanup(home: str, freed: int, items: list[str], kind: str = "cleanup", now: float | None = None) -> None:
    with _lock:
        data = load(home)
        data["cleanups"].append({"t": int(now or time.time()), "freed": int(freed), "kind": kind,
                                 "count": len(items), "items": items[:50]})
        data["cleanups"] = data["cleanups"][-MAX_CLEANUPS:]
        _save(home, data)


def growth(snapshots: list[dict], cats: dict, now: float | None = None, min_days: float = 7,
           min_bytes: int = 100_000_000, top: int = 3) -> dict | None:
    """What grew since a snapshot at least min_days old (the newest such, else the oldest
    with category data): {"since": t, "items": [[category, delta_bytes], ...]}."""
    now = now or time.time()
    old = [s for s in snapshots if s.get("cats") and now - s.get("t", now) >= min_days * 86400]
    base = old[-1] if old else next((s for s in snapshots if s.get("cats") and now - s.get("t", now) >= 86400), None)
    if not base:
        return None
    deltas = [[c, int(v - base["cats"].get(c, 0))] for c, v in cats.items()]
    deltas = sorted([d for d in deltas if d[1] >= min_bytes], key=lambda d: -d[1])[:top]
    return {"since": base["t"], "items": deltas} if deltas else None
