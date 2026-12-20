"""User settings, stored as JSON in ~/.config/reclaim/settings.json."""
from __future__ import annotations

import json
import os

THEMES = ("system", "dark", "light", "black")
ACCENTS = ("mint", "lime", "blue", "violet", "amber", "rose", "teal")

DEFAULTS = {
    "theme": "dark",
    "accent": "mint",
    "reduce_motion": False,
    "stale_days": 30,
    "avd_stale_days": 90,
    "excludes": [],
    "ignored": [],
    "large_min_mb": 100,
    "dup_min_mb": 1,
    "reminder": False,
    "reminder_gb": 5,
    "auto_clean": False,
    "low_disk_alert": False,
    "low_disk_pct": 10,
}

_INT_RANGES = {
    "stale_days": (1, 3650), "avd_stale_days": (1, 3650),
    "large_min_mb": (1, 1_000_000), "dup_min_mb": (0, 1_000_000), "reminder_gb": (1, 10_000), "low_disk_pct": (2, 50),
}


def path(home: str) -> str:
    return os.path.join(home, ".config", "reclaim", "settings.json")


def validate(values: dict, base: dict | None = None) -> dict:
    """Merge `values` into `base` (defaults if None), keeping only valid entries."""
    out = dict(base or DEFAULTS)
    for k, v in (values or {}).items():
        if k not in DEFAULTS:
            continue
        if k == "theme" and v in THEMES or k == "accent" and v in ACCENTS:
            out[k] = v
        elif k in ("reduce_motion", "reminder", "auto_clean", "low_disk_alert") and isinstance(v, bool):
            out[k] = v
        elif k in _INT_RANGES and isinstance(v, (int, float)) and not isinstance(v, bool):
            lo, hi = _INT_RANGES[k]
            out[k] = int(min(max(v, lo), hi))
        elif k == "excludes" and isinstance(v, list):
            out[k] = sorted({os.path.abspath(os.path.expanduser(p)) for p in v
                             if isinstance(p, str) and p.strip()})[:500]
        elif k == "ignored" and isinstance(v, list):
            out[k] = sorted({x for x in v if isinstance(x, str)})[:2000]
    return out


def load(home: str) -> dict:
    try:
        with open(path(home)) as f:
            return validate(json.load(f))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(home: str, values: dict) -> dict:
    merged = validate(values, load(home))
    p = path(home)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(merged, f, indent=2)
    os.replace(tmp, p)
    return merged
