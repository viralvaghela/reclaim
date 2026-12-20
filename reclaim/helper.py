#!/usr/bin/python3
"""Root helper, run via pkexec. Reads a JSON list of operations on stdin and
writes a JSON list of results on stdout.

It does NOT run arbitrary commands: only the operations below, and each one
re-checks its arguments against the live system before acting.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from reclaim import parsers as P  # noqa: E402

ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "LANG": "C",
       "DEBIAN_FRONTEND": "noninteractive"}
MAX_OPS = 200


class Refused(Exception):
    pass


def sh(argv: list[str], timeout: int = 1800) -> str:
    p = subprocess.run(argv, capture_output=True, text=True, env=ENV, timeout=timeout,
                       stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip()[-300:] or f"{argv[0]} exit code {p.returncode}")
    return p.stdout


def op_snap_remove(op: dict) -> str:
    name, rev = str(op.get("name", "")), str(op.get("revision", ""))
    if not P.SNAP_NAME_RE.match(name) or not rev.isdigit():
        raise Refused("bad snap name or revision")
    if (name, rev) not in P.parse_snap_disabled(sh(["/usr/bin/snap", "list", "--all", name])):
        raise Refused(f"{name} revision {rev} is not an old (disabled) revision")
    sh(["/usr/bin/snap", "remove", name, f"--revision={rev}"])
    return f"removed {name} revision {rev}"


def validate_apt_purge(requested: list[str], autoremovable: set[str], running_kernel: str | None) -> None:
    if not requested:
        raise Refused("no packages given")
    for p in requested:
        if not isinstance(p, str) or not P.PKG_RE.match(p):
            raise Refused(f"bad package name {p!r}")
        if p not in autoremovable:
            raise Refused(f"{p} is not an unneeded package")
        if running_kernel and P.is_kernel_package(p) and P.kernel_version(p) == running_kernel:
            raise Refused(f"{p} belongs to the running kernel")


PROTECTED_SNAPS = {"snapd", "snap-store", "firmware-updater", "desktop-security-center", "prompting-client",
                   "snapd-desktop-integration", "bare"}


def validate_snap_app_removal(name: str, installed: bool, has_desktop: bool) -> None:
    if not P.SNAP_NAME_RE.match(name) or name in PROTECTED_SNAPS or name.startswith("core"):
        raise Refused("this snap can't be removed here")
    if not installed:
        raise Refused(f"{name} is not installed")
    if not has_desktop:
        raise Refused(f"{name} is not an app with a desktop entry")


def op_snap_remove_app(op: dict) -> str:
    """Uninstall a snap *app*: it must be installed, have a desktop entry, and
    not be a base, runtime or part of the system. snapd keeps an automatic
    snapshot of its data, so `snap restore` can bring the data back."""
    import glob
    name = str(op.get("name", ""))
    validate_snap_app_removal(name, True, True)
    sh(["/usr/bin/snap", "list", name])  # raises if not installed
    validate_snap_app_removal(name, True, bool(glob.glob(f"/var/lib/snapd/desktop/applications/{name}_*.desktop")))
    sh(["/usr/bin/snap", "remove", name])
    return f"removed {name}"


def preflight() -> None:
    """Don't start package changes on a broken package system (an interrupted
    install, for example): report it instead."""
    audit = sh(["/usr/bin/dpkg", "--audit"]).strip()
    if audit:
        raise Refused("a previous install didn't finish. Run 'sudo dpkg --configure -a' in a terminal first.")


def op_apt_purge(op: dict) -> str:
    preflight()
    pkgs = op.get("packages")
    if not isinstance(pkgs, list):
        raise Refused("packages must be a list")
    allowed = set(P.parse_apt_removals(sh(["/usr/bin/apt-get", "-s", "autoremove"])))
    validate_apt_purge(pkgs, allowed, P.kernel_version(os.uname().release))
    # Make sure apt wouldn't drag anything else along with them.
    would_remove = set(P.parse_apt_removals(sh(["/usr/bin/apt-get", "-s", "purge", *pkgs])))
    extra = would_remove - allowed
    if extra:
        raise Refused(f"would also remove needed packages: {', '.join(sorted(extra))}")
    sh(["/usr/bin/apt-get", "-y", "purge", *pkgs])
    return f"removed {len(pkgs)} packages"


def op_apt_clean(op: dict) -> str:
    sh(["/usr/bin/apt-get", "clean"])
    return "cleared downloaded package files"


def op_journal_vacuum(op: dict) -> str:
    size = str(op.get("size", ""))
    if not P.JOURNAL_SIZE_RE.match(size):
        raise Refused("bad size")
    sh(["/usr/bin/journalctl", f"--vacuum-size={size}"])
    return f"trimmed logs to {size}"


def op_crash_clear(op: dict) -> str:
    n = 0
    with os.scandir("/var/crash") as it:
        for e in it:
            if e.is_file(follow_symlinks=False):
                os.unlink(e.path)
                n += 1
    return f"removed {n} crash reports"


APT_PROTECTED = {
    "gnome-shell", "gdm3", "nautilus", "gnome-control-center", "gnome-terminal", "ptyxis", "gnome-session",
    "gnome-settings-daemon", "apt", "dpkg", "snapd", "systemd", "network-manager", "ubuntu-session", "sudo",
    "polkitd", "pkexec", "plasma-desktop", "dolphin", "konsole", "xfce4-session", "cinnamon", "update-manager",
}


def validate_apt_app_removal(name: str, removes: list[str], owns_desktop: bool, priority: str,
                             essential: str) -> None:
    if not P.PKG_RE.match(name) or name in APT_PROTECTED:
        raise Refused("this package can't be removed here")
    if not owns_desktop:
        raise Refused(f"{name} is not an app with a desktop entry")
    if priority in ("required", "important") or essential == "yes":
        raise Refused(f"{name} is an essential system package")
    removed = {r.split(":")[0] for r in removes}
    if removed != {name}:
        others = sorted(removed - {name})
        raise Refused("removing it would also remove " + (", ".join(others[:8]) or "nothing") +
                      ". Use App Center or apt if you really mean to.")


def op_apt_remove_app(op: dict) -> str:
    """Uninstall one apt-installed desktop app, only if apt would remove
    nothing but that package (its unneeded libraries are offered later as
    'Packages no longer needed'). Uses remove, not purge: system settings stay."""
    preflight()
    name = str(op.get("name", ""))
    if not P.PKG_RE.match(name):
        raise Refused("bad package name")
    files = sh(["/usr/bin/dpkg-query", "-L", name]).splitlines()
    owns = any(f.startswith("/usr/share/applications/") and f.endswith(".desktop") for f in files)
    meta = sh(["/usr/bin/dpkg-query", "-W", "-f", "${Priority}\t${Essential}", name]).split("\t")
    sim = P.parse_apt_simulation(sh(["/usr/bin/apt-get", "-s", "remove", name]))
    validate_apt_app_removal(name, sim["remove"], owns, meta[0] if meta else "", meta[1] if len(meta) > 1 else "")
    sh(["/usr/bin/apt-get", "-y", "remove", name])
    return f"removed {name}"


def op_rotated_logs_clear(op: dict) -> str:
    n = 0
    root = "/var/log"
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not (dirpath == root and d == "journal")
                       and not os.path.islink(os.path.join(dirpath, d))]
        for name in files:
            p = os.path.join(dirpath, name)
            if P.is_rotated_log(name) and os.path.isfile(p) and not os.path.islink(p):
                os.unlink(p)
                n += 1
    return f"removed {n} old log files"


def op_coredump_clear(op: dict) -> str:
    n = 0
    with os.scandir("/var/lib/systemd/coredump") as it:
        for e in it:
            if e.is_file(follow_symlinks=False):
                os.unlink(e.path)
                n += 1
    return f"removed {n} crash dumps"


def op_dpkg_purge_rc(op: dict) -> str:
    preflight()
    pkgs = op.get("packages")
    if not isinstance(pkgs, list) or not pkgs:
        raise Refused("packages must be a non-empty list")
    residual = set(P.parse_dpkg_residual(sh(["/usr/bin/dpkg-query", "-W", "-f",
                                             "${db:Status-Abbrev}\t${binary:Package}\n"])))
    for p in pkgs:
        if not isinstance(p, str) or not P.PKG_RE.match(p):
            raise Refused(f"bad package name {p!r}")
        if p not in residual:
            raise Refused(f"{p} is not a removed package with leftover settings")
        if not P.residual_purgeable(p):
            raise Refused(f"{p} is a system package whose settings are kept")
    sh(["/usr/bin/dpkg", "--purge", *pkgs])
    return f"removed settings of {len(pkgs)} packages"


OPS = {
    "apt_remove_app": op_apt_remove_app,
    "rotated_logs_clear": op_rotated_logs_clear,
    "coredump_clear": op_coredump_clear,
    "dpkg_purge_rc": op_dpkg_purge_rc,
    "snap_remove": op_snap_remove,
    "apt_purge": op_apt_purge,
    "apt_clean": op_apt_clean,
    "journal_vacuum": op_journal_vacuum,
    "crash_clear": op_crash_clear,
    "snap_remove_app": op_snap_remove_app,
}


def handle(ops) -> list[dict]:
    if not isinstance(ops, list) or len(ops) > MAX_OPS:
        raise Refused("expected a list of operations")
    results = []
    for op in ops:
        fn = OPS.get(op.get("op")) if isinstance(op, dict) else None
        try:
            if fn is None:
                raise Refused("unknown operation")
            results.append({"ok": True, "msg": fn(op)})
        except Exception as e:  # report per operation, keep going
            results.append({"ok": False, "msg": f"{type(e).__name__}: {e}"})
    return results


def main() -> int:
    if os.geteuid() != 0:
        print("reclaim helper must run as root (via pkexec)", file=sys.stderr)
        return 1
    try:
        print(json.dumps(handle(json.load(sys.stdin))))
    except (ValueError, Refused) as e:
        print(f"bad request: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
