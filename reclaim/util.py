"""Small helpers: running commands, measuring and safely deleting folders."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time

ENV = {**os.environ, "LC_ALL": "C", "LANG": "C"}

# A folder containing this file (and everything below it) is never scanned.
IGNORE_MARKER = ".reclaim-ignore"

# Never delete inside these, whatever a scanner says.
PROTECTED = (".ssh", ".gnupg", ".password-store", ".local/share/keyrings", ".pki")


def run(argv: list[str], input: str | None = None, timeout: int = 60) -> tuple[int, str, str]:
    if shutil.which(argv[0]) is None:
        return 127, "", f"{argv[0]} not found"
    try:
        p = subprocess.run(argv, input=input, capture_output=True, text=True,
                           timeout=timeout, env=ENV, stdin=None if input is not None else subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    except OSError as e:
        return 126, "", str(e)


def disk_usage(path: str) -> int:
    """Bytes actually used on disk. Doesn't follow symlinks, counts hard links
    once, and stays on one filesystem."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    if not stat.S_ISDIR(st.st_mode):
        return st.st_blocks * 512
    seen: set[tuple[int, int]] = set()
    total = st.st_blocks * 512
    stack = [path]
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    s = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if s.st_nlink > 1:
                    key = (s.st_dev, s.st_ino)
                    if key in seen:
                        continue
                    seen.add(key)
                total += s.st_blocks * 512
                if stat.S_ISDIR(s.st_mode) and s.st_dev == st.st_dev:
                    stack.append(e.path)
    return total


def last_activity(project_dir: str) -> float:
    """Newest mtime among a project folder, its top-level entries and git index."""
    newest = 0.0
    candidates = [project_dir, os.path.join(project_dir, ".git", "index")]
    try:
        with os.scandir(project_dir) as it:
            candidates += [e.path for e in it]
    except OSError:
        pass
    for p in candidates:
        try:
            newest = max(newest, os.lstat(p).st_mtime)
        except OSError:
            pass
    return newest


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} TB"


def ago(ts: float, now: float | None = None) -> str:
    days = int(((now or time.time()) - ts) // 86400)
    if days < 1:
        return "today"
    if days < 60:
        return f"{days} day{'s' if days != 1 else ''} ago"
    if days < 730:
        return f"{days // 30} months ago"
    return f"{days // 365} years ago"


def days_since(ts: float) -> float:
    return (time.time() - ts) / 86400


def tilde(path: str, home: str) -> str:
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


class UnsafePath(Exception):
    pass


def check_deletable(path: str, home: str, min_depth: int = 2) -> str:
    """Return the real path if it's OK to delete, else raise UnsafePath.

    Rules: must be inside home, at least min_depth levels below it, not inside a
    protected folder, and its parent folders must not be symlinks pointing elsewhere.
    """
    home_real = os.path.realpath(home)
    ap = os.path.abspath(path)
    real = os.path.join(os.path.realpath(os.path.dirname(ap)), os.path.basename(ap))
    if not real.startswith(home_real + os.sep):
        raise UnsafePath(f"outside home folder: {path}")
    rel = os.path.relpath(real, home_real)
    if rel.startswith("..") or len(rel.split(os.sep)) < min_depth:
        raise UnsafePath(f"too close to the home folder: {path}")
    for p in PROTECTED:
        if rel == p or rel.startswith(p + os.sep):
            raise UnsafePath(f"protected folder: {path}")
    return real


def _onexc(func, p, exc):
    # Read-only files/folders (Go module cache, some build outputs): make writable and retry.
    if isinstance(exc, PermissionError):
        try:
            os.chmod(os.path.dirname(p), 0o700)
            if not os.path.islink(p):
                os.chmod(p, 0o700)
            func(p)
            return
        except OSError:
            pass
    raise exc


def remove(path: str, home: str, min_depth: int = 2) -> None:
    real = check_deletable(path, home, min_depth)
    if os.path.islink(real) or not os.path.isdir(real):
        os.unlink(real)
    else:
        shutil.rmtree(real, onexc=_onexc)


def empty_dir(path: str, home: str) -> None:
    real = check_deletable(path, home, min_depth=2)
    if not os.path.isdir(real) or os.path.islink(real):
        return
    with os.scandir(real) as it:
        for e in list(it):
            remove(e.path, home, min_depth=3)


# ---- running apps ------------------------------------------------------------

def running_processes() -> list[tuple[str, str]]:
    """(name, executable path) of the current user's processes. The name is
    /proc/PID/comm (at most 15 characters); the path may be empty."""
    procs = []
    uid = os.getuid()
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return procs
    for pid in pids:
        base = f"/proc/{pid}"
        try:
            if os.stat(base).st_uid != uid:
                continue
            with open(base + "/comm") as f:
                comm = f.read().strip()
        except OSError:
            continue
        try:
            exe = os.readlink(base + "/exe")
        except OSError:
            exe = ""
        procs.append((comm, exe.removesuffix(" (deleted)")))
    return procs


def guard_running(guard: dict | None, procs: list[tuple[str, str]] | None = None) -> bool:
    """True if the app a guard describes is running. guard: {"names": [...]
    (exact process or executable names), "exe": [...] (substrings of the
    executable path)}."""
    if not guard:
        return False
    names = {n.lower() for n in guard.get("names", [])}
    exes = [e.lower() for e in guard.get("exe", [])]
    for comm, exe in (running_processes() if procs is None else procs):
        if comm.lower() in names or os.path.basename(exe).lower() in names:
            return True
        if exe and any(e in exe.lower() for e in exes):
            return True
    return False
