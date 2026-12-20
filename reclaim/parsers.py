"""Pure parsers for command output. Kept free of side effects so they are easy
to test and can be shared with the root helper."""
from __future__ import annotations

import json
import re

# Single-letter suffixes (journalctl "1.5G") are binary; "MB"/"GB" (flatpak,
# docker) are decimal; "MiB" is binary.
_UNITS = {
    "": 1, "B": 1, "BYTES": 1,
    "K": 1024, "KB": 1000, "KIB": 1024,
    "M": 1024**2, "MB": 1000**2, "MIB": 1024**2,
    "G": 1024**3, "GB": 1000**3, "GIB": 1024**3,
    "T": 1024**4, "TB": 1000**4, "TIB": 1024**4,
}
_SIZE_RE = re.compile(r"^\s*([\d.]+)\s*([A-Za-z]*)\s*$")


def parse_size(text: str) -> int:
    m = _SIZE_RE.match(text.replace("\u00a0", " "))
    if not m:
        raise ValueError(f"unrecognised size: {text!r}")
    unit = m.group(2).upper()
    if unit not in _UNITS:
        raise ValueError(f"unrecognised unit in {text!r}")
    return int(float(m.group(1)) * _UNITS[unit])


# ---- snap -------------------------------------------------------------------

SNAP_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def parse_snap_disabled(out: str) -> list[tuple[str, str]]:
    """`snap list --all` -> [(name, revision)] for disabled (old) revisions."""
    result = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 4:
            continue
        name, rev, notes = parts[0], parts[2], parts[-1]
        if "disabled" in notes.split(",") and rev.isdigit() and SNAP_NAME_RE.match(name):
            result.append((name, rev))
    return result


# ---- apt / dpkg ---------------------------------------------------------------

PKG_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]*(:[a-z0-9]+)?$")
_KVER_RE = re.compile(r"\d+\.\d+\.\d+-\d+")


def parse_apt_removals(out: str) -> list[str]:
    """`apt-get -s autoremove|purge` -> package names it would remove."""
    pkgs = []
    for line in out.splitlines():
        if line.startswith(("Remv ", "Purg ")):
            pkgs.append(line.split()[1])
    return pkgs


def is_kernel_package(name: str) -> bool:
    """Versioned kernel packages: linux-image-6.8.0-45-generic, linux-headers-6.8.0-45, ..."""
    return name.startswith("linux-") and _KVER_RE.search(name) is not None


def kernel_version(text: str) -> str | None:
    m = _KVER_RE.search(text)
    return m.group(0) if m else None


def parse_dpkg_sizes(out: str) -> dict[str, int]:
    """dpkg-query -f '${binary:Package}\\t${Package}\\t${Installed-Size}\\n' -> {name: bytes}."""
    sizes = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[2].strip().isdigit():
            continue
        b = int(parts[2]) * 1024
        sizes[parts[0]] = b
        sizes.setdefault(parts[1], b)
    return sizes


# ---- flatpak -------------------------------------------------------------------

def parse_flatpak_unused(out: str) -> list[tuple[str, str]]:
    """Table printed by `flatpak uninstall --unused` before its prompt -> [(ref, branch)]."""
    refs = []
    for line in out.splitlines():
        tokens = [t.strip() for t in line.split("\t") if t.strip()]
        if len(tokens) >= 4 and re.fullmatch(r"\d+\.", tokens[0]) and tokens[-1] == "r":
            refs.append((tokens[-3], tokens[-2]))
    return refs


def parse_flatpak_installed_size(info: str) -> int:
    for line in info.splitlines():
        key, _, value = line.strip().partition(":")
        if key == "Installed":
            try:
                return parse_size(value)
            except ValueError:
                return 0
    return 0


# ---- docker --------------------------------------------------------------------

def parse_docker_df(out: str) -> dict[str, int]:
    """`docker system df --format '{{json .}}'` -> {Type: reclaimable bytes}."""
    result = {}
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            reclaimable = row.get("Reclaimable", "0B").split("(")[0].strip()
            result[row["Type"]] = parse_size(reclaimable)
        except (ValueError, KeyError):
            continue
    return result


# ---- journald ------------------------------------------------------------------

JOURNAL_SIZE_RE = re.compile(r"^\d{1,5}[KMG]$")


def parse_journal_usage(out: str) -> int:
    m = re.search(r"take up ([\d.]+\s*[A-Za-z]+)", out)
    return parse_size(m.group(1)) if m else 0


def parse_dpkg_residual(out: str) -> list[str]:
    """Packages that were removed but left config files behind ("rc" state),
    from: dpkg-query -W -f '${db:Status-Abbrev}\\t${binary:Package}\\n'"""
    pkgs = []
    for line in out.splitlines():
        status, _, name = line.partition("\t")
        if status.strip() == "rc" and PKG_RE.match(name.strip()):
            pkgs.append(name.strip())
    return pkgs


# Rotated or compressed logs: syslog.1, auth.log.2.gz, dmesg.0, kern.log.old, Xorg.0.log.old
ROTATED_LOG_RE = re.compile(r"(\.\d+(\.(gz|xz|zst|bz2))?|\.(gz|xz|zst|bz2)|\.old)$")


def is_rotated_log(name: str) -> bool:
    return bool(ROTATED_LOG_RE.search(name))


def parse_apt_simulation(out: str) -> dict[str, list[str]]:
    """'Remv pkg [...]' and 'Inst pkg ...' lines of apt-get -s."""
    res: dict[str, list[str]] = {"remove": [], "install": []}
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 2 and p[0] in ("Remv", "Purg"):
            res["remove"].append(p[1])
        elif len(p) >= 2 and p[0] == "Inst":
            res["install"].append(p[1])
    return res


# Leftover settings of these are never purged: their purge scripts can touch boot,
# disk-unlock or network configuration that other installed packages still use.
RESIDUAL_PROTECTED_PREFIXES = ("grub", "shim", "cryptsetup", "lvm2", "mdadm", "initramfs", "systemd",
                               "network-manager", "netplan", "plymouth", "dracut", "zfs", "btrfs", "efibootmgr",
                               "ubuntu-", "base-", "libc", "openssh", "sudo", "polkit", "dbus", "udev")


def residual_purgeable(name: str) -> bool:
    return not name.startswith(RESIDUAL_PROTECTED_PREFIXES)
