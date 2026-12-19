import os
import time

import pytest

from reclaim import engine, helper
from reclaim import parsers as P
from reclaim.scanners.user import find_project_junk
from reclaim.util import UnsafePath, check_deletable, empty_dir, human, remove


# ---- parsers -------------------------------------------------------------------

SNAP_LIST = """\
Name         Version   Rev    Tracking         Publisher   Notes
astral-uv    0.13.15   1885   latest/stable    lengau*     classic
astral-uv    0.13.10   1864   latest/stable    lengau*     disabled,classic
core22       20261106  3177   latest/stable    canonical** base
firefox      140.0     6000   latest/stable    mozilla**   disabled
"""


def test_parse_snap_disabled():
    assert P.parse_snap_disabled(SNAP_LIST) == [("astral-uv", "1864"), ("firefox", "6000")]


def test_parse_sizes():
    assert P.parse_size("1.5G") == int(1.5 * 1024**3)
    assert P.parse_size("301.2 MB") == 301_200_000
    assert P.parse_size("512kB") == 512_000
    assert P.parse_size("0B") == 0
    with pytest.raises(ValueError):
        P.parse_size("lots")


APT_SIM = """\
NOTE: This is only a simulation!
0 upgraded, 0 newly installed, 4 to remove and 0 not upgraded.
Remv libfoo1 [1.0-1]
Remv linux-image-6.8.0-45-generic [6.8.0-45.45]
Remv linux-headers-6.8.0-45 [6.8.0-45.45]
Purg libbar:i386 [2.0]
"""


def test_parse_apt_and_kernels():
    pkgs = P.parse_apt_removals(APT_SIM)
    assert pkgs == ["libfoo1", "linux-image-6.8.0-45-generic", "linux-headers-6.8.0-45", "libbar:i386"]
    assert [p for p in pkgs if P.is_kernel_package(p)] == pkgs[1:3]
    assert not P.is_kernel_package("linux-firmware")
    assert not P.is_kernel_package("linux-generic")
    assert P.kernel_version("7.0.0-48-generic") == "7.0.0-48"


def test_parse_flatpak_unused():
    out = ("\n\n 1.\t   \torg.freedesktop.Platform.GL.nvidia-595-99-02\t1.4\tr\n"
           " 2.\t   \torg.gnome.Platform\t47\tr\n\n"
           "Proceed with these changes to the user installation? [Y/n]: n\n")
    assert P.parse_flatpak_unused(out) == [
        ("org.freedesktop.Platform.GL.nvidia-595-99-02", "1.4"), ("org.gnome.Platform", "47")]
    assert P.parse_flatpak_installed_size("      Ref: x\nInstalled: 301.2 MB\n") == 301_200_000


def test_parse_docker_and_journal():
    out = ('{"Active":"1","Reclaimable":"1.23GB (45%)","Size":"2.7GB","TotalCount":"5","Type":"Images"}\n'
           '{"Active":"0","Reclaimable":"512kB","Size":"512kB","TotalCount":"0","Type":"Build Cache"}\n')
    assert P.parse_docker_df(out) == {"Images": 1_230_000_000, "Build Cache": 512_000}
    assert P.parse_journal_usage("Archived and active journals take up 1.5G in the file system.") == int(1.5 * 1024**3)


def test_human():
    assert human(0) == "0 B"
    assert human(1_500_000) == "1.5 MB"


# ---- safety -------------------------------------------------------------------

def test_check_deletable(tmp_path):
    home = str(tmp_path)
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / ".ssh" / "keys").mkdir(parents=True)
    assert check_deletable(str(tmp_path / "a" / "b"), home)
    for bad in (home, str(tmp_path / "a"), "/etc/passwd", str(tmp_path / ".ssh" / "keys"),
                str(tmp_path / "a" / ".." / ".." / "x" / "y")):
        with pytest.raises(UnsafePath):
            check_deletable(bad, home)


def test_symlinked_parent_escaping_home_is_refused(tmp_path):
    home, outside = tmp_path / "home", tmp_path / "outside"
    (outside / "victim").mkdir(parents=True)
    (home / "code").mkdir(parents=True)
    (home / "code" / "link").symlink_to(outside)
    with pytest.raises(UnsafePath):
        remove(str(home / "code" / "link" / "victim"), str(home))
    assert (outside / "victim").exists()


def test_remove_symlink_removes_only_link(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "keep.txt").write_text("x")
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "node_modules").symlink_to(tmp_path / "docs")
    remove(str(tmp_path / "p" / "node_modules"), str(tmp_path))
    assert (tmp_path / "docs" / "keep.txt").exists()


def test_empty_dir_handles_readonly(tmp_path):
    cache = tmp_path / ".cache" / "go"
    ro = cache / "ro"
    ro.mkdir(parents=True)
    (ro / "f").write_text("x")
    (ro / "f").chmod(0o444)
    ro.chmod(0o555)
    empty_dir(str(cache), str(tmp_path))
    assert cache.exists() and not any(cache.iterdir())


# ---- project discovery --------------------------------------------------------

def test_find_project_junk(tmp_path):
    def mk(rel, content=""):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    mk("code/web/package.json"); mk("code/web/node_modules/x/index.js")
    mk("code/web/node_modules/dep/node_modules/y.js")       # nested: not reported separately
    mk("code/rs/Cargo.toml"); mk("code/rs/target/debug/a")
    mk("Pictures/target/photo.jpg")                          # no Cargo.toml: ignored
    mk("code/py/.venv/pyvenv.cfg")
    mk(".hidden/proj/package.json"); mk(".hidden/proj/node_modules/z")  # hidden: skipped
    mk("Downloads/Editor/resources/app/package.json")                  # installed Electron app
    mk("Downloads/Editor/resources/app/node_modules/e.js")
    found = {(k, os.path.relpath(p, tmp_path)) for k, p, _ in find_project_junk(str(tmp_path))}
    assert found == {("node", "code/web/node_modules"), ("rust", "code/rs/target"), ("venv", "code/py/.venv")}


def test_sandbox_scan_has_no_system_items(tmp_path):
    (tmp_path / ".cache" / "pip").mkdir(parents=True)
    (tmp_path / ".cache" / "pip" / "big").write_bytes(os.urandom(2 * 1024 * 1024))
    res = engine.scan(str(tmp_path), sandbox=True)
    assert [i.id for i in res.items] == ["cache:pip"]
    assert not any(i.needs_root for i in res.items)


def test_stale_project_preselected_fresh_not(tmp_path):
    for name, days in (("old", 100), ("new", 0)):
        p = tmp_path / "code" / name
        (p / "node_modules").mkdir(parents=True)
        (p / "package.json").write_text("{}")
        (p / "package-lock.json").write_text("{}")
        (p / "node_modules" / "blob").write_bytes(os.urandom(2 * 1024 * 1024))
        t = time.time() - days * 86400
        for q in (p / "node_modules", p / "package.json", p / "package-lock.json", p):
            os.utime(q, (t, t))
    res = engine.scan(str(tmp_path), sandbox=True)
    pre = {i.title: i.preselect for i in res.items}
    assert pre == {"node_modules in old": True, "node_modules in new": False}


# ---- root helper validation ---------------------------------------------------

def test_helper_apt_validation():
    allowed = {"libfoo1", "linux-image-6.8.0-45-generic", "linux-image-7.0.0-48-generic"}
    helper.validate_apt_purge(["libfoo1"], allowed, "7.0.0-48")
    for bad in (["bash"], ["libfoo1; rm -rf /"], [], ["linux-image-7.0.0-48-generic"]):
        with pytest.raises(helper.Refused):
            helper.validate_apt_purge(bad, allowed, "7.0.0-48")


def test_helper_rejects_unknown_and_bad_args():
    res = helper.handle([{"op": "rm_rf", "path": "/"}, {"op": "journal_vacuum", "size": "1G; reboot"},
                         {"op": "snap_remove", "name": "../x", "revision": "1"}])
    assert [r["ok"] for r in res] == [False, False, False]
