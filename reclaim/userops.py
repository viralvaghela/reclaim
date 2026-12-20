"""Cleanup operations that run as the current user but need more than
deleting a folder. Like the root helper, each one re-checks what it is given.

  firefox_history    clear history from places.sqlite, keeping bookmarks
  empty_other_trash  empty <mount>/.Trash-<uid> on another drive
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import stat

from .util import check_deletable


class Refused(Exception):
    pass


# ---- Firefox -------------------------------------------------------------------------

# Run in order inside one transaction. Tables that don't exist in this Firefox version are skipped.
_FIREFOX_SQL = [
    ("moz_historyvisits", "DELETE FROM moz_historyvisits"),
    ("moz_historyvisits_extra", "DELETE FROM moz_historyvisits_extra"),
    ("moz_inputhistory", "DELETE FROM moz_inputhistory"),
    ("moz_places_metadata", "DELETE FROM moz_places_metadata"),
    ("moz_places_metadata_search_queries", "DELETE FROM moz_places_metadata_search_queries"),
    ("moz_annos", "DELETE FROM moz_annos WHERE place_id NOT IN "
                  "(SELECT fk FROM moz_bookmarks WHERE fk IS NOT NULL)"),
    ("moz_places", "DELETE FROM moz_places WHERE id NOT IN "
                   "(SELECT fk FROM moz_bookmarks WHERE fk IS NOT NULL)"),
    ("moz_places", "UPDATE moz_places SET visit_count = 0, last_visit_date = NULL"),
    ("moz_places_extra", "DELETE FROM moz_places_extra WHERE place_id NOT IN (SELECT id FROM moz_places)"),
    ("moz_origins", "DELETE FROM moz_origins WHERE id NOT IN (SELECT origin_id FROM moz_places)"),
]


def clear_firefox_history(places: str) -> int:
    """Remove visits and visited pages from a places.sqlite, keeping bookmarked
    pages (Firefox keeps bookmarks in the same database). Returns rows removed."""
    con = sqlite3.connect(places, timeout=2, isolation_level=None)
    try:
        con.execute("PRAGMA busy_timeout = 2000")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "moz_places" not in tables or "moz_bookmarks" not in tables:
            raise Refused(f"{places} doesn't look like a Firefox history database")
        removed = 0
        con.execute("BEGIN IMMEDIATE")
        try:
            for table, sql in _FIREFOX_SQL:
                if table in tables and ("moz_origins" not in sql or "moz_origins" in tables):
                    removed += max(0, con.execute(sql).rowcount)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        con.execute("VACUUM")  # really remove the deleted rows from the file
        return removed
    except sqlite3.OperationalError as e:
        if "locked" in str(e):
            raise Refused("Firefox is using its history database. Close Firefox and try again.") from e
        raise
    finally:
        con.close()


def op_firefox_history(op: dict, home: str) -> str:
    profiles = op.get("profiles")
    if not isinstance(profiles, list) or not profiles:
        raise Refused("no Firefox profiles given")
    total = 0
    for prof in profiles:
        if not isinstance(prof, str):
            raise Refused("bad profile")
        places = os.path.join(prof, "places.sqlite")
        check_deletable(places, home, min_depth=3)  # inside home, not in a protected folder
        if os.path.islink(places) or not os.path.isfile(places):
            raise Refused(f"no history database in {prof}")
        total += clear_firefox_history(places)
        form = os.path.join(prof, "formhistory.sqlite")
        if os.path.isfile(form) and not os.path.islink(form):
            check_deletable(form, home, min_depth=3)
            os.unlink(form)  # Firefox recreates it empty
    return f"cleared {total} history entries"


OPS = {"firefox_history": op_firefox_history}


def run(op: dict, home: str) -> str:
    fn = OPS.get(op.get("op")) if isinstance(op, dict) else None
    if fn is None:
        raise Refused("unknown operation")
    return fn(op, home)


# ---- Trash on other drives --------------------------------------------------------------

def _mount_points() -> set[str]:
    try:
        with open("/proc/mounts") as f:
            return {line.split()[1].replace("\\040", " ") for line in f if len(line.split()) > 2}
    except OSError:
        return set()


def other_trash_dirs(mounts: list[str], uid: int | None = None) -> list[str]:
    """<mount>/.Trash-<uid> folders that exist and belong to this user."""
    uid = os.getuid() if uid is None else uid
    out = []
    for m in mounts:
        t = os.path.join(m, f".Trash-{uid}")
        try:
            st = os.lstat(t)
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode) and st.st_uid == uid:
            out.append(t)
    return out


def empty_other_trash(path: str, mounts: set[str] | None = None, uid: int | None = None) -> None:
    """Empty one of files/, info/ or expunged/ inside <mount>/.Trash-<uid>."""
    uid = os.getuid() if uid is None else uid
    mounts = _mount_points() if mounts is None else mounts
    ap = os.path.abspath(path)
    sub, trash = os.path.basename(ap), os.path.dirname(ap)
    if sub not in ("files", "info", "expunged") or os.path.basename(trash) != f".Trash-{uid}":
        raise Refused(f"not a Trash folder: {path}")
    if os.path.dirname(trash) not in mounts:
        raise Refused(f"not on a mounted drive: {path}")
    for p in (trash, ap):
        st = os.lstat(p)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid:
            raise Refused(f"not your Trash folder: {p}")
    with os.scandir(ap) as it:
        for e in list(it):
            if e.is_dir(follow_symlinks=False):
                shutil.rmtree(e.path)
            else:
                os.unlink(e.path)
