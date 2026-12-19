import os
import time

import pytest

from reclaim import history, settings, storage
from reclaim.api import Api
from reclaim.util import UnsafePath


def test_settings_validate_and_roundtrip(tmp_path):
    home = str(tmp_path)
    s = settings.save(home, {"theme": "light", "accent": "nope", "stale_days": 99999, "bogus": 1,
                             "excludes": ["~/x", "", 5], "reduce_motion": "yes"})
    assert s["theme"] == "light" and s["accent"] == "mint" and s["stale_days"] == 3650
    assert "bogus" not in s and s["reduce_motion"] is False
    assert s["excludes"] == [os.path.expanduser("~/x")]
    assert settings.load(home)["theme"] == "light"


def test_history_throttles_snapshots(tmp_path):
    home, t = str(tmp_path), time.time()
    history.add_snapshot(home, 100, 1000, 5, 3, now=t)
    history.add_snapshot(home, 90, 1000, 5, 3, now=t + 60)        # same hour: replaces
    history.add_snapshot(home, 80, 1000, 5, 3, now=t + 7200)      # new point
    history.add_cleanup(home, 123, ["a", "b"], now=t)
    h = history.load(home)
    assert [s["free"] for s in h["snapshots"]] == [90, 80]
    assert h["cleanups"][0]["count"] == 2


def test_trash_follows_freedesktop_spec(tmp_path):
    home = tmp_path
    (home / "Downloads").mkdir()
    f = home / "Downloads" / "big file.iso"
    f.write_bytes(b"x" * 10)
    name = storage.trash(str(f), str(home))
    assert not f.exists()
    assert (home / ".local/share/Trash/files" / name).read_bytes() == b"x" * 10
    info = (home / ".local/share/Trash/info" / (name + ".trashinfo")).read_text()
    assert "Path=" + str(f).replace(" ", "%20") in info and "DeletionDate=" in info
    # same name again gets a numbered name
    f.write_bytes(b"y")
    assert storage.trash(str(f), str(home)) == "big file.2.iso"


def test_trash_refuses_unsafe(tmp_path):
    (tmp_path / "Documents").mkdir()
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "id").write_text("k")
    for bad in (str(tmp_path / "Documents"), str(tmp_path / ".ssh" / "id"), "/etc/hostname"):
        with pytest.raises((UnsafePath, ValueError)):
            storage.trash(bad, str(tmp_path))


def test_duplicates_ignore_hardlinks_and_unique(tmp_path):
    a = tmp_path / "a.bin"; a.write_bytes(os.urandom(200_000))
    (tmp_path / "copy").mkdir(); (tmp_path / "copy" / "a.bin").write_bytes(a.read_bytes())
    b = tmp_path / "b.bin"; b.write_bytes(os.urandom(200_000))
    os.link(b, tmp_path / "b-link.bin")                       # hard link: not a duplicate
    c = tmp_path / "c.bin"; c.write_bytes(a.read_bytes()[:-1] + b"Z")  # same size, different end
    (tmp_path / "node_modules").mkdir(); (tmp_path / "node_modules" / "a.bin").write_bytes(a.read_bytes())
    res = storage.find_duplicates(str(tmp_path), 1)
    assert len(res["groups"]) == 1
    assert sorted(os.path.relpath(f["path"], tmp_path) for f in res["groups"][0]["files"]) == ["a.bin", "copy/a.bin"]
    assert res["wasted"] == 200_000


def test_du_tree_and_large_files(tmp_path):
    (tmp_path / "v").mkdir(); (tmp_path / "v" / "movie.mkv").write_bytes(os.urandom(3 * 1024 * 1024))
    (tmp_path / "small.txt").write_text("hi")
    tree = storage.du_tree(str(tmp_path), depth=2)
    assert tree["children"][0]["name"] == "v" and tree["size"] >= 3 * 1024 * 1024
    files = storage.large_files(str(tmp_path), 1024 * 1024)
    assert [(f["name"], f["type"]) for f in files] == [("movie.mkv", "video")]


def test_api_whitelist_and_home_boundary(tmp_path):
    api = Api(str(tmp_path), sandbox=True)
    with pytest.raises(ValueError):
        api.call("__init__", {})
    with pytest.raises(ValueError):
        api.call("storage", {"path": "/etc"})
    with pytest.raises(ValueError):
        api.set_reminder(True)                                  # disabled in test mode
    assert api.call("get_settings", {})["theme"] == "dark"
    assert api.call("trash", {"paths": ["/etc/passwd"]})["results"][0]["ok"] is False


def test_api_scan_ignore_and_excludes(tmp_path):
    (tmp_path / ".cache" / "pip").mkdir(parents=True)
    (tmp_path / ".cache" / "pip" / "x").write_bytes(os.urandom(2 * 1024 * 1024))
    p = tmp_path / "code" / "app"
    (p / "node_modules").mkdir(parents=True); (p / "package.json").write_text("{}")
    (p / "node_modules" / "x").write_bytes(os.urandom(2 * 1024 * 1024))
    api = Api(str(tmp_path), sandbox=True)
    ids = {i["id"] for i in api.scan()["items"]}
    assert "cache:pip" in ids and any(i.startswith("node:") for i in ids)
    api.ignore("cache:pip")
    api.set_settings({"excludes": [str(tmp_path / "code")]})
    ids = {i["id"] for i in api.scan()["items"]}
    assert ids == set()


def test_helper_refuses_system_snaps():
    from reclaim import helper
    res = helper.handle([{"op": "snap_remove_app", "name": n} for n in ("snapd", "core22", "bare", "../x", "snap-store")])
    assert [r["ok"] for r in res] == [False] * 5


def test_leftovers_only_for_uninstalled(tmp_path):
    from reclaim import apps
    for d in ("snap/kept/x", "snap/gone/common", ".var/app/org.a.Gone/data", ".var/app/org.a.Kept/data"):
        (tmp_path / d).mkdir(parents=True)
        (tmp_path / d / "f").write_bytes(b"x" * 5000)
    found = apps.leftovers(str(tmp_path), {"kept"}, {"org.a.Kept"})
    assert sorted(f["id"] for f in found) == ["gone", "org.a.Gone"]
    assert apps.leftovers(str(tmp_path), None, None) == []   # unknown package lists: guess nothing
