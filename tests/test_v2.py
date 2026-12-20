"""Tests for browsers/app caches, privacy, user ops, system parsers, clutter,
similar images, apps (apt validation, AppImages, startup) and auto-clean."""
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from reclaim import apps, cli, engine, finders, helper, parsers as P, settings, userops  # noqa: E402
from reclaim.api import Api  # noqa: E402
from reclaim.model import CAT_BROWSERS, CAT_PRIVACY, Action, Context, Item, Safety  # noqa: E402
from reclaim.scanners import browsers  # noqa: E402
from reclaim.util import guard_running  # noqa: E402


def touch(path, size=0, text=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text.encode() if text is not None else os.urandom(size))


def fake_places(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript("""
      CREATE TABLE moz_origins (id INTEGER PRIMARY KEY, host TEXT);
      CREATE TABLE moz_places (id INTEGER PRIMARY KEY, url TEXT, visit_count INTEGER, last_visit_date INTEGER,
                               origin_id INTEGER);
      CREATE TABLE moz_historyvisits (id INTEGER PRIMARY KEY, place_id INTEGER);
      CREATE TABLE moz_bookmarks (id INTEGER PRIMARY KEY, fk INTEGER);
      INSERT INTO moz_origins VALUES (1, 'kept.example'), (2, 'gone.example');
      INSERT INTO moz_places VALUES (1, 'https://kept.example/', 4, 1, 1), (2, 'https://gone.example/', 2, 1, 2);
      INSERT INTO moz_historyvisits VALUES (1, 1), (2, 2);
      INSERT INTO moz_bookmarks VALUES (1, 1), (2, NULL);
    """)
    con.commit()
    con.close()


# ---- guards -------------------------------------------------------------------------

def test_guard_matches_name_and_exe():
    procs = [("bash", "/usr/bin/bash"), ("chrome", "/opt/google/chrome/chrome")]
    assert guard_running({"names": ["google-chrome"], "exe": ["/google/chrome/"]}, procs)
    assert not guard_running({"names": ["chromium"], "exe": ["chromium"]}, procs)
    assert guard_running({"names": ["bash"]}, procs)
    assert not guard_running(None, procs)


def test_clean_refuses_while_app_open(tmp_path, monkeypatch):
    home = str(tmp_path)
    touch(os.path.join(home, ".cache/x/y/file"), 10)
    item = Item(id="x", category=CAT_BROWSERS, title="X cache", size=10, safety=Safety.SAFE, why="", restore="",
                action=Action("empty_dirs", paths=[os.path.join(home, ".cache/x/y")], guard={"app": "X", "names": ["x"]}))
    monkeypatch.setattr(engine, "guard_running", lambda g, procs=None: True)
    out = engine.clean([item], home)[0]
    assert not out.ok and "Close X" in out.message
    assert os.path.exists(os.path.join(home, ".cache/x/y/file"))
    out = engine.clean([item], home, check_guards=False)[0]
    assert out.ok and not os.path.exists(os.path.join(home, ".cache/x/y/file"))


# ---- browsers & app caches -------------------------------------------------------------

def browser_home(home):
    prof = os.path.join(home, ".config/google-chrome/Default")
    touch(os.path.join(prof, "Preferences"), text="{}")
    touch(os.path.join(prof, "History"), 2000)
    touch(os.path.join(prof, "Cookies"), 2000)
    touch(os.path.join(prof, "Bookmarks"), text="{}")
    touch(os.path.join(home, ".cache/google-chrome/Default/Cache/data"), 3000)
    ff = os.path.join(home, ".mozilla/firefox/p.default")
    fake_places(os.path.join(ff, "places.sqlite"))
    touch(os.path.join(ff, "cookies.sqlite"), 500)
    touch(os.path.join(home, ".cache/mozilla/firefox/p.default/cache2/a"), 4000)
    code = os.path.join(home, ".config/Code")
    touch(os.path.join(code, "User/settings.json"), text="{}")
    touch(os.path.join(code, "Cache/Cache_Data/a"), 1000)
    touch(os.path.join(code, "Code Cache/js/a"), 1000)
    touch(os.path.join(home, ".cache/pip/http/a"), 100)          # a developer cache: not "other"
    touch(os.path.join(home, ".cache/mystery/a"), 100)


def test_browser_items(tmp_path):
    home = str(tmp_path)
    browser_home(home)
    items = {i.id: i for i in browsers.scan_browsers(Context(home=home))[0]}
    assert items["browser-cache:chrome"].preselect and items["browser-cache:firefox"].preselect
    for iid in ("browser-history:chrome", "browser-cookies:chrome", "browser-history:firefox", "browser-cookies:firefox"):
        assert items[iid].category == CAT_PRIVACY and not items[iid].preselect and items[iid].always_show
    assert items["browser-cookies:chrome"].warning
    assert items["browser-history:firefox"].action.kind == "user_op"
    assert all(i.action.guard for i in items.values())
    chrome_hist = items["browser-history:chrome"].action.paths
    assert not any(p.endswith("Bookmarks") for p in chrome_hist)


def test_electron_and_other_caches(tmp_path):
    home = str(tmp_path)
    browser_home(home)
    items = {i.id: i for i in browsers.scan_app_caches(Context(home=home))[0]}
    code = items["electron:~/.config/Code"]
    assert code.title == "Visual Studio Code cache" and code.preselect
    assert all("User" not in p for p in code.action.paths)
    assert "cache-other:mystery" in items and not items["cache-other:mystery"].preselect
    assert "cache-other:pip" not in items and "cache-other:google-chrome" not in items


def test_sandbox_scan_shows_tiny_privacy_items(tmp_path):
    home = str(tmp_path)
    browser_home(home)
    touch(os.path.join(home, ".local/share/recently-used.xbel"), text="<xbel/>")
    ids = {i.id for i in engine.scan(home, sandbox=True).items}
    assert {"recent-files", "browser-history:firefox", "browser-cookies:chrome"} <= ids
    assert "cache-other:mystery" not in ids  # under 1 MB and not a privacy item


# ---- user ops ------------------------------------------------------------------------

def test_firefox_history_keeps_bookmarks(tmp_path):
    home = str(tmp_path)
    prof = os.path.join(home, ".mozilla/firefox/p.default")
    fake_places(os.path.join(prof, "places.sqlite"))
    touch(os.path.join(prof, "formhistory.sqlite"), 100)
    userops.run({"op": "firefox_history", "profiles": [prof]}, home)
    con = sqlite3.connect(os.path.join(prof, "places.sqlite"))
    assert con.execute("SELECT url, visit_count FROM moz_places").fetchall() == [("https://kept.example/", 0)]
    assert con.execute("SELECT count(*) FROM moz_historyvisits").fetchone()[0] == 0
    assert con.execute("SELECT host FROM moz_origins").fetchall() == [("kept.example",)]
    assert not os.path.exists(os.path.join(prof, "formhistory.sqlite"))


def test_firefox_history_refuses_outside_home(tmp_path):
    other = tmp_path / "other"
    fake_places(str(other / "p" / "places.sqlite"))
    home = tmp_path / "home"
    home.mkdir()
    with pytest.raises(Exception):
        userops.run({"op": "firefox_history", "profiles": [str(other / "p")]}, str(home))
    with pytest.raises(userops.Refused):
        userops.run({"op": "rm_rf"}, str(home))


def test_other_trash_validation(tmp_path):
    uid = os.getuid()
    mnt = tmp_path / "drive"
    files = mnt / f".Trash-{uid}" / "files"
    (files / "dir").mkdir(parents=True)
    (files / "a.txt").write_text("x")
    assert userops.other_trash_dirs([str(mnt)], uid) == [str(mnt / f".Trash-{uid}")]
    with pytest.raises(userops.Refused):
        userops.empty_other_trash(str(files), mounts=set(), uid=uid)  # not a mount point
    with pytest.raises(userops.Refused):
        userops.empty_other_trash(str(mnt / "Documents"), mounts={str(mnt)}, uid=uid)
    userops.empty_other_trash(str(files), mounts={str(mnt)}, uid=uid)
    assert os.listdir(files) == []


# ---- system parsers & helper validation ----------------------------------------------------

def test_dpkg_residual_and_protection():
    out = "rc \tfoo\nii \tbar\nrc \tgrub-pc\nrc \tlinux-image-6.8.0-1-generic\n"
    assert P.parse_dpkg_residual(out) == ["foo", "grub-pc", "linux-image-6.8.0-1-generic"]
    assert not P.residual_purgeable("grub-pc") and not P.residual_purgeable("systemd-oomd")
    assert P.residual_purgeable("foo") and P.residual_purgeable("linux-image-6.8.0-1-generic")


def test_rotated_logs():
    for n in ("syslog.1", "auth.log.2.gz", "dmesg.0", "Xorg.0.log.old", "history.log.12.xz"):
        assert P.is_rotated_log(n), n
    for n in ("syslog", "kern.log", "Xorg.0.log", "wtmp", "lastlog"):
        assert not P.is_rotated_log(n), n


def test_apt_app_removal_validation():
    sim = P.parse_apt_simulation("Remv obsidian [1.5]\nRemv ubuntu-desktop [1]\n")
    assert sim["remove"] == ["obsidian", "ubuntu-desktop"]
    with pytest.raises(helper.Refused, match="also remove ubuntu-desktop"):
        helper.validate_apt_app_removal("obsidian", sim["remove"], True, "optional", "no")
    helper.validate_apt_app_removal("obsidian", ["obsidian"], True, "optional", "no")
    for args in (("nautilus", ["nautilus"], True, "optional", "no"),
                 ("foo", ["foo"], False, "optional", "no"),
                 ("foo", ["foo"], True, "important", "no"),
                 ("foo", ["foo"], True, "optional", "yes")):
        with pytest.raises(helper.Refused):
            helper.validate_apt_app_removal(*args)


# ---- clutter -------------------------------------------------------------------------------

def test_clutter_rules(tmp_path):
    home = str(tmp_path)
    os.makedirs(os.path.join(home, "Docs/a/b/c"))           # nested empty: report Docs/a only
    os.makedirs(os.path.join(home, "Public"))               # top-level folder: never reported
    os.makedirs(os.path.join(home, "Templates"))
    touch(os.path.join(home, "Templates/Empty Document"), text="")
    touch(os.path.join(home, "Docs/empty.txt"), text="")
    touch(os.path.join(home, "Docs/__init__.py"), text="")
    touch(os.path.join(home, "proj/.git/HEAD"), text="ref")
    os.makedirs(os.path.join(home, "proj/empty"))
    touch(os.path.join(home, "proj/empty.txt"), text="")
    os.symlink("/nope/nothing", os.path.join(home, "Docs/broken"))
    os.symlink(os.path.join(home, "Docs"), os.path.join(home, "Docs/fine"))
    r = finders.find_clutter(home)
    rel = lambda k: sorted(os.path.relpath(x["path"], home) for x in r[k])  # noqa: E731
    assert rel("empty_dirs") == ["Docs/a"]
    assert rel("empty_files") == ["Docs/empty.txt"]
    assert rel("broken_links") == ["Docs/broken"]


# ---- similar images --------------------------------------------------------------------------

def test_group_similar():
    a, b, c = 0x0F0F0F0F0F0F0F0F, 0x0F0F0F0F0F0F0F0E, 0xF0F0F0F0F0F0F0F0
    groups = finders.group_similar([("a", a), ("b", b), ("c", c)], 3)
    assert [sorted(g) for g in groups] == [["a", "b"]]
    assert finders.group_similar([("a", a), ("c", c)], 10) == []


def _photo(path, w, h, shift=0):
    gi = pytest.importorskip("gi")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    buf = bytearray()
    for y in range(h):
        for x in range(w):
            v = ((x * 255 // w) ^ (y * 255 // h)) & 0xFF
            buf += bytes([min(255, v + shift), min(255, (v * 2) % 256), min(255, 255 - v + shift)])
    pb = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(buf)), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pb.savev(path, "png", [], [])


def test_similar_images_end_to_end(tmp_path):
    home = str(tmp_path)
    _photo(os.path.join(home, "Pictures/a.png"), 160, 120)
    _photo(os.path.join(home, "Pictures/a-small.png"), 80, 60)
    _photo(os.path.join(home, "Pictures/sub/a-bright.png"), 160, 120, shift=10)
    r = finders.find_similar_images(home, "medium", min_bytes=0)
    assert len(r["groups"]) == 1
    names = [f["name"] for f in r["groups"][0]["files"]]
    assert set(names) == {"a.png", "a-small.png", "a-bright.png"} and names[-1] == "a-small.png"
    again = finders.find_similar_images(home, "medium", min_bytes=0)
    assert again["hashed"] == 0  # all from the cache


# ---- apps ----------------------------------------------------------------------------------

def test_autostart_toggle(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    home, sysdir = str(tmp_path / "home"), str(tmp_path / "xdg")
    touch(os.path.join(sysdir, "sys.desktop"), text="[Desktop Entry]\nType=Application\nName=Sys\nExec=sys\n")
    touch(os.path.join(home, ".config/autostart/mine.desktop"),
          text="[Desktop Entry]\nType=Application\nName=Mine\nExec=mine\n[Desktop Action x]\nHidden=keep\n")
    by = lambda: {e["file"]: e for e in apps.list_autostart(home, sysdir)}  # noqa: E731
    assert by()["sys.desktop"]["enabled"] and by()["mine.desktop"]["enabled"]
    apps.set_autostart(home, "sys.desktop", False, sysdir)
    e = by()["sys.desktop"]
    assert not e["enabled"] and e["source"] == "override"
    assert "Hidden" not in open(os.path.join(sysdir, "sys.desktop")).read()   # system file untouched
    apps.set_autostart(home, "sys.desktop", True, sysdir)
    assert not os.path.exists(os.path.join(home, ".config/autostart/sys.desktop"))
    apps.set_autostart(home, "mine.desktop", False, sysdir)
    assert not by()["mine.desktop"]["enabled"]
    apps.set_autostart(home, "mine.desktop", True, sysdir)
    text = open(os.path.join(home, ".config/autostart/mine.desktop")).read()
    assert by()["mine.desktop"]["enabled"] and "Hidden=keep" in text  # other groups untouched
    with pytest.raises(ValueError):
        apps.set_autostart(home, "../evil.desktop", False, sysdir)


def test_appimage_uninstall_goes_to_trash(tmp_path):
    home = str(tmp_path)
    img = os.path.join(home, "Applications/Tool-1.2.3-x86_64.AppImage")
    touch(img, 2000)
    desk = os.path.join(home, ".local/share/applications/tool.desktop")
    touch(desk, text=f"[Desktop Entry]\nType=Application\nName=Tool\nExec={img}\n")
    found = apps.list_appimages(home)
    assert [a["name"] for a in found] == ["Tool"] and found[0]["integrations"] == [desk]
    api = Api(home, sandbox=True)
    api._apps = {("appimage", img): found[0]}
    api.uninstall_app("appimage", img)
    assert not os.path.exists(img) and not os.path.exists(desk)
    assert os.path.exists(os.path.join(home, ".local/share/Trash/files/Tool-1.2.3-x86_64.AppImage"))
    assert apps._appimage_name("krita-5.2.2-x86_64.AppImage") == "krita"


def test_thumbnails_only_for_found_images(tmp_path):
    api = Api(str(tmp_path), sandbox=True)
    api._similar = set()
    assert api.thumbnails(["/etc/passwd"]) == {}


# ---- auto-clean & settings ----------------------------------------------------------------------

def test_auto_clean_only_takes_regenerated_caches():
    def it(iid, cat, safety=Safety.SAFE, pre=True, kind="empty_dirs", blocked=""):
        return Item(id=iid, category=cat, title=iid, size=1, safety=safety, preselect=pre, why="", restore="",
                    action=Action(kind, root_op={} if kind == "root" else None), blocked=blocked)
    items = [it("cache", "Developer caches"), it("browser", CAT_BROWSERS), it("open", CAT_BROWSERS, blocked="x"),
             it("root", "Logs & crash reports", kind="root"), it("proj", "Project build folders", Safety.REVIEW),
             it("thumbs", "Trash & thumbnails"), it("cmd", "Containers", kind="command"),
             it("hist", CAT_PRIVACY, Safety.REVIEW, pre=False)]
    assert [i.id for i in cli.auto_clean_items(items)] == ["cache", "browser"]
    assert settings.validate({"auto_clean": True})["auto_clean"] is True
    assert settings.validate({"auto_clean": "yes"})["auto_clean"] is False


def test_simulated_uninstall_in_test_mode(tmp_path, monkeypatch):
    import reclaim.api as api_mod
    calls = []

    def fake_run(argv, input=None, timeout=60):
        calls.append(argv)
        if argv[:2] == ["dpkg", "--audit"]:
            return 0, "", ""
        if argv[:2] == ["dpkg-query", "-L"]:
            return 0, "/usr/share/applications/foo.desktop\n", ""
        if argv[:2] == ["dpkg-query", "-W"]:
            return 0, "optional\tno", ""
        if argv[:3] == ["apt-get", "-s", "remove"]:
            extra = "Remv ubuntu-desktop [1]\n" if argv[3] == "bar" else ""
            return 0, f"Remv {argv[3]} [1.0]\n{extra}", ""
        raise AssertionError(f"unexpected command {argv}")
    monkeypatch.setattr(api_mod, "run", fake_run)
    api = Api(str(tmp_path), sandbox=True)
    app = lambda i: {"kind": "apt", "id": i, "name": i.title(), "size": 5, "protected": False}  # noqa: E731
    api._apps = {("apt", "foo"): app("foo"), ("apt", "bar"): app("bar")}
    res = api.uninstall_app("apt", "foo")
    assert res["simulated"] and ("apt", "foo") in api._simulated
    with pytest.raises(ValueError, match="would also remove ubuntu-desktop"):
        api.uninstall_app("apt", "bar")
    assert not any(c[0] in ("pkexec", "apt") or "-y" in c for c in calls)  # nothing real ran


def test_ignore_marker_keeps_folders_out_of_every_scan(tmp_path):
    from reclaim import storage
    from reclaim.scanners.user import find_project_junk
    home = str(tmp_path)
    for base in ("code", "fixtures/code"):
        touch(os.path.join(home, base, "app/package.json"), text="{}")
        touch(os.path.join(home, base, "app/node_modules/x/a.js"), 10)
        os.makedirs(os.path.join(home, base, "app/empty/sub"))
    touch(os.path.join(home, "fixtures/.reclaim-ignore"), text="")
    touch(os.path.join(home, "fixtures/big.bin"), 3 * 1024 * 1024)
    found = [os.path.relpath(p, home) for _k, p, _d in find_project_junk(home)]
    assert found == ["code/app/node_modules"]
    assert not any("fixtures" in f["path"] for f in storage.large_files(home, 1024 * 1024))
    assert not any("fixtures" in x["path"] for k in ("empty_dirs", "empty_files", "broken_links") for x in finders.find_clutter(home)[k])


# ---- v1.0 ------------------------------------------------------------------------------------

def test_udisks_health_parsing():
    from reclaim.storage import parse_udisks_health
    objs = {
        "/d/nvme": {"org.freedesktop.UDisks2.NVMe.Controller": {"SmartUpdated": 1, "SmartCriticalWarning": [],
                                                                  "SmartTemperature": 314, "SmartPowerOnHours": 2490}},
        "/d/sata": {"org.freedesktop.UDisks2.Drive.Ata": {"SmartSupported": True, "SmartEnabled": True, "SmartUpdated": 1,
                                                            "SmartFailing": True, "SmartTemperature": 0}},
        "/b/p1": {"org.freedesktop.UDisks2.Block": {"Drive": "/d/nvme", "Device": b"/dev/nvme0n1p2\0"}},
        "/b/s1": {"org.freedesktop.UDisks2.Block": {"Drive": "/d/sata", "Device": b"/dev/sda1\0"}},
        "/b/x": {"org.freedesktop.UDisks2.Block": {"Drive": "/", "Device": b"/dev/loop0\0"}},
    }
    h = parse_udisks_health(objs)
    assert h["/dev/nvme0n1p2"] == {"ok": True, "warnings": [], "temp_c": 41, "hours": 2490}
    assert h["/dev/sda1"]["ok"] is False and h["/dev/sda1"]["temp_c"] is None
    assert "/dev/loop0" not in h


def test_growth_since_last_week():
    from reclaim import history
    now = 1_800_000_000
    snaps = [{"t": now - 20 * 86400, "cats": {"A": 1e9}}, {"t": now - 8 * 86400, "cats": {"A": 2e9, "B": 5e9}},
             {"t": now - 86400, "cats": {"A": 9e9}}]
    g = history.growth(snaps, {"A": 3.5e9, "B": 5.05e9, "C": 4e8}, now=now)
    assert g["since"] == now - 8 * 86400 and g["items"] == [["A", 1_500_000_000], ["C", 400_000_000]]
    assert history.growth([{"t": now - 3600, "cats": {"A": 1}}], {"A": 9e9}, now=now) is None


def test_low_disk_threshold_and_old_downloads(tmp_path):
    from reclaim.scanners.user import _old_downloads
    assert cli.low_disk(9, 100, 10) and not cli.low_disk(10, 100, 10) and not cli.low_disk(5, 0, 10)
    dl = tmp_path / "Downloads"; dl.mkdir()
    for n in ("old.zip", "new.pdf", "setup.deb"):
        (dl / n).write_bytes(b"x" * 5000)
    os.utime(dl / "old.zip", (1, 1)); os.utime(dl / "setup.deb", (1, 1))
    it = _old_downloads(str(tmp_path))
    assert len(it) == 1 and it[0].contents == ["old.zip"] and not it[0].preselect and it[0].action.kind == "trash_paths"
    assert settings.validate({"low_disk_pct": 99})["low_disk_pct"] == 50


def test_save_card_and_cli_categories(tmp_path):
    import base64
    from reclaim.model import CATEGORY_KEYS, CATEGORY_ORDER
    api = Api(str(tmp_path), sandbox=True)
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 20
    path = api.save_card("data:image/png;base64," + base64.b64encode(png).decode())["path"]
    assert path.startswith(str(tmp_path / "Pictures")) and open(path, "rb").read() == png
    for bad in ("data:image/png;base64,AAAA", "data:text/html;base64,PGI+", "../../x"):
        with pytest.raises(ValueError):
            api.save_card(bad)
    assert set(CATEGORY_KEYS.values()) == set(CATEGORY_ORDER)
