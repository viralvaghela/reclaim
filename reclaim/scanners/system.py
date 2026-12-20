"""System-level junk: old snap revisions, unused flatpak runtimes, old kernels,
apt leftovers, logs and crash reports."""
from __future__ import annotations

import glob
import os
import shutil
import stat

from .. import parsers as P
from ..model import (CAT_APPS, CAT_LOGS, CAT_PACKAGES, Action, Item, Safety)
from ..util import run

JOURNAL_KEEP = "200M"
JOURNAL_KEEP_BYTES = 200 * 1024**2


def scan_snaps(ctx):
    if not shutil.which("snap"):
        return [], []
    rc, out, err = run(["snap", "list", "--all"])
    if rc != 0:
        return [], [f"Snap: couldn't list snaps ({err.strip() or rc})."]
    items = []
    for name, rev in P.parse_snap_disabled(out):
        try:
            size = os.stat(f"/var/lib/snapd/snaps/{name}_{rev}.snap").st_blocks * 512
        except OSError:
            size = 0
        items.append(Item(
            id=f"snap:{name}:{rev}", category=CAT_APPS,
            title=f"{name}: old version (revision {rev})",
            size=size, safety=Safety.SAFE, preselect=True,
            why="Snap keeps the previous version of each app after an update so it can roll back. "
                "The current version is untouched.",
            restore="Not needed. To keep fewer old versions in future: sudo snap set system refresh.retain=2",
            location="/var/lib/snapd",
            action=Action("root", root_op={"op": "snap_remove", "name": name, "revision": rev}),
        ))
    return items, []


def scan_flatpak(ctx):
    if not shutil.which("flatpak"):
        return [], []
    items = []
    for inst in ("user", "system"):
        _, out, _ = run(["flatpak", "uninstall", f"--{inst}", "--unused"], input="n\n", timeout=120)
        refs = P.parse_flatpak_unused(out)
        if not refs:
            continue
        size = 0
        for ref, branch in refs:
            _, info, _ = run(["flatpak", "info", f"--{inst}", ref, branch])
            size += P.parse_flatpak_installed_size(info)
        items.append(Item(
            id=f"flatpak-unused:{inst}", category=CAT_PACKAGES,
            title=f"Unused Flatpak runtimes ({len(refs)}, {inst} install)",
            size=size, safety=Safety.SAFE, preselect=True,
            why="Shared libraries and drivers that no installed Flatpak app uses any more.",
            restore="Flatpak downloads them again automatically if an app needs them.",
            contents=[f"{r}//{b}" for r, b in refs],
            location=os.path.join(ctx.home, ".local/share/flatpak") if inst == "user" else "/var/lib/flatpak",
            action=Action("command", argv=["flatpak", "uninstall", f"--{inst}", "--unused", "-y", "--noninteractive"]),
        ))
    return items, []


def _dpkg_sizes(pkgs: list[str]) -> dict[str, int]:
    if not pkgs:
        return {}
    _, out, _ = run(["dpkg-query", "-W", "-f", "${binary:Package}\t${Package}\t${Installed-Size}\n", *pkgs])
    return P.parse_dpkg_sizes(out)


def scan_apt(ctx):
    if not shutil.which("apt-get"):
        return [], []
    items, notes = [], []
    rc, out, err = run(["apt-get", "-s", "autoremove"], timeout=120)
    if rc != 0:
        notes.append(f"apt: couldn't check for unneeded packages ({err.strip()[:120]}).")
        pkgs = []
    else:
        pkgs = P.parse_apt_removals(out)
    running = P.kernel_version(os.uname().release)
    sizes = _dpkg_sizes(pkgs)

    by_kernel: dict[str, list[str]] = {}
    others = []
    for p in pkgs:
        if P.is_kernel_package(p):
            v = P.kernel_version(p)
            if v == running:
                continue  # belt and braces: never offer the running kernel
            by_kernel.setdefault(v, []).append(p)
        else:
            others.append(p)

    for ver, kp in sorted(by_kernel.items()):
        items.append(Item(
            id=f"kernel:{ver}", category=CAT_PACKAGES, title=f"Old Linux kernel {ver}",
            size=sum(sizes.get(p, 0) for p in kp), safety=Safety.SAFE, preselect=True,
            why=f"An older kernel kept as a fallback. You're running {running}, and Ubuntu keeps it plus one spare.",
            restore="Newer kernels arrive with updates; an old one can be reinstalled with apt.",
            contents=kp, location="/usr", action=Action("root", root_op={"op": "apt_purge", "packages": kp}),
        ))
    if others:
        items.append(Item(
            id="apt-autoremove", category=CAT_PACKAGES,
            title=f"Packages no longer needed ({len(others)})",
            size=sum(sizes.get(p, 0) for p in others), safety=Safety.REVIEW,
            why="Libraries installed automatically for software you've since removed. "
                "Nothing installed depends on them (this is what 'apt autoremove' would remove).",
            restore="Reinstall any of them with: sudo apt install <name>",
            contents=others, location="/usr", action=Action("root", root_op={"op": "apt_purge", "packages": others}),
        ))

    debs = glob.glob("/var/cache/apt/archives/*.deb")
    size = 0
    for d in debs:
        try:
            size += os.stat(d).st_blocks * 512
        except OSError:
            pass
    if debs:
        items.append(Item(
            id="apt-cache", category=CAT_PACKAGES, title=f"Downloaded package files ({len(debs)})",
            size=size, safety=Safety.SAFE, preselect=True,
            why="Installer files apt keeps after installing updates. The software is already installed.",
            restore="apt downloads them again if ever needed.",
            where="/var/cache/apt/archives", location="/var/cache/apt", action=Action("root", root_op={"op": "apt_clean"}),
        ))
    return items, notes


def scan_logs(ctx):
    items = []
    if shutil.which("journalctl"):
        _, out, _ = run(["journalctl", "--disk-usage"])
        usage = P.parse_journal_usage(out)
        if usage > JOURNAL_KEEP_BYTES:
            items.append(Item(
                id="journal", category=CAT_LOGS, title="Old system logs",
                size=usage - JOURNAL_KEEP_BYTES, safety=Safety.SAFE, preselect=True,
                why=f"System log history. The newest {JOURNAL_KEEP}B is kept for troubleshooting.",
                restore="Can't be restored, but recent logs are kept.",
                where="/var/log/journal", location="/var/log",
                action=Action("root", root_op={"op": "journal_vacuum", "size": JOURNAL_KEEP}),
            ))
    crashes = [p for p in glob.glob("/var/crash/*") if os.path.isfile(p) and not os.path.islink(p)]
    size = sum(os.stat(p).st_blocks * 512 for p in crashes)
    if crashes:
        items.append(Item(
            id="crash", category=CAT_LOGS, title=f"Crash reports ({len(crashes)})",
            size=size, safety=Safety.SAFE, preselect=True,
            why="Memory dumps saved when an app crashed. Only useful for filing bug reports.",
            restore="Not needed.", where="/var/crash", location="/var/crash",
            action=Action("root", root_op={"op": "crash_clear"}),
        ))
    return items, []


ROTATED_LOG_ROOT = "/var/log"
COREDUMP_DIR = "/var/lib/systemd/coredump"


def rotated_logs(root: str = ROTATED_LOG_ROOT) -> tuple[list[str], int, bool]:
    """Old rotated/compressed log files under /var/log (not the journal).
    Returns (paths, bytes, complete): complete is False if some folders couldn't be read."""
    found, size, complete = [], 0, True
    for dirpath, dirnames, files in os.walk(root, onerror=lambda e: None):
        dirnames[:] = [d for d in dirnames if not (dirpath == root and d == "journal")]
        for d in dirnames:
            if not os.access(os.path.join(dirpath, d), os.R_OK | os.X_OK):
                complete = False
        for n in files:
            if not P.is_rotated_log(n):
                continue
            p = os.path.join(dirpath, n)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                found.append(p)
                size += st.st_blocks * 512
    return found, size, complete


def scan_old_logs(ctx):
    items = []
    paths, size, complete = rotated_logs()
    if paths:
        items.append(Item(
            id="rotated-logs", category=CAT_LOGS, title=f"Old rotated log files ({len(paths)}{'' if complete else '+'})",
            size=size, safety=Safety.SAFE, preselect=True,
            why="Older copies of text logs (syslog.1, auth.log.2.gz, …) that the system already rotated out. "
                "Current logs are kept.",
            restore="Can't be restored, but current logs are kept.", where=ROTATED_LOG_ROOT, location="/var/log",
            action=Action("root", root_op={"op": "rotated_logs_clear"}),
        ))
    cores = []
    try:
        cores = [e for e in os.scandir(COREDUMP_DIR) if e.is_file(follow_symlinks=False)]
    except OSError:
        pass
    if cores:
        items.append(Item(
            id="coredumps", category=CAT_LOGS, title=f"App crash dumps ({len(cores)})",
            size=sum(e.stat(follow_symlinks=False).st_blocks * 512 for e in cores), safety=Safety.SAFE, preselect=True,
            why="Memory snapshots systemd saved when programs crashed. Only useful to developers debugging a crash.",
            restore="Not needed.", where=COREDUMP_DIR, location=COREDUMP_DIR,
            action=Action("root", root_op={"op": "coredump_clear"}),
        ))
    return items, []


def _conffile_sizes(pkgs: list[str]) -> int:
    _, out, _ = run(["dpkg-query", "-W", "-f", "${Conffiles}\n", *pkgs])
    total = 0
    for line in out.splitlines():
        p = line.split()
        if p and p[0].startswith("/"):
            try:
                total += os.lstat(p[0]).st_blocks * 512
            except OSError:
                pass
    return total


def scan_residual(ctx):
    if not shutil.which("dpkg-query"):
        return [], []
    _, out, _ = run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${binary:Package}\n"])
    pkgs = [p for p in P.parse_dpkg_residual(out) if P.residual_purgeable(p)]
    if not pkgs:
        return [], []
    return [Item(
        id="dpkg-residual", category=CAT_PACKAGES, title=f"Settings left by removed packages ({len(pkgs)})",
        size=max(_conffile_sizes(pkgs), 4096 * len(pkgs)), safety=Safety.REVIEW, always_show=True,
        why="System-wide config files of packages you removed (they show as 'rc' in dpkg). "
            "apt keeps them in case you reinstall. Your personal settings at home aren't affected.",
        restore="Reinstalling a package creates fresh default settings. Your old changes, if any, are lost.",
        contents=pkgs, location="/etc", action=Action("root", root_op={"op": "dpkg_purge_rc", "packages": pkgs}),
    )], []


SCANNERS = [scan_snaps, scan_flatpak, scan_apt, scan_logs, scan_old_logs, scan_residual]
