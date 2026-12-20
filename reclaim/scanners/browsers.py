"""Browsers and desktop apps: caches (safe), history and cookies (privacy,
never pre-selected), Electron app caches, and everything else in ~/.cache.

Browsers are found in their deb, snap and Flatpak locations. Anything that
belongs to a browser carries a guard, so it's only cleaned while the browser
is closed.
"""
from __future__ import annotations

import glob
import os
from concurrent.futures import ThreadPoolExecutor

from ..model import CAT_BROWSERS, CAT_PRIVACY, Action, Item, Safety
from ..util import disk_usage, tilde

S, R = Safety.SAFE, Safety.REVIEW

# ---- browser locations ----------------------------------------------------------

# Chromium-based browsers: (id, name, guard, config roots, cache roots), relative to home.
CHROMIUMS = [
    ("chrome", "Google Chrome", {"names": ["google-chrome"], "exe": ["/google/chrome/"]},
     [".config/google-chrome", ".var/app/com.google.Chrome/config/google-chrome"],
     [".cache/google-chrome", ".var/app/com.google.Chrome/cache/google-chrome"]),
    ("chromium", "Chromium", {"names": ["chromium", "chromium-browser"], "exe": ["chromium"]},
     [".config/chromium", "snap/chromium/common/chromium", ".var/app/org.chromium.Chromium/config/chromium"],
     [".cache/chromium", "snap/chromium/common/.cache/chromium", ".var/app/org.chromium.Chromium/cache/chromium"]),
    ("brave", "Brave", {"names": ["brave", "brave-browser"], "exe": ["brave"]},
     [".config/BraveSoftware/Brave-Browser", "snap/brave/current/.config/BraveSoftware/Brave-Browser",
      ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser"],
     [".cache/BraveSoftware/Brave-Browser", "snap/brave/common/.cache/BraveSoftware/Brave-Browser",
      ".var/app/com.brave.Browser/cache/BraveSoftware/Brave-Browser"]),
    ("edge", "Microsoft Edge", {"names": ["msedge", "microsoft-edge"], "exe": ["/microsoft/msedge"]},
     [".config/microsoft-edge", ".var/app/com.microsoft.Edge/config/microsoft-edge"],
     [".cache/microsoft-edge", ".var/app/com.microsoft.Edge/cache/microsoft-edge"]),
    ("vivaldi", "Vivaldi", {"names": ["vivaldi-bin", "vivaldi"], "exe": ["/vivaldi/"]},
     [".config/vivaldi", ".var/app/com.vivaldi.Vivaldi/config/vivaldi"],
     [".cache/vivaldi", ".var/app/com.vivaldi.Vivaldi/cache/vivaldi"]),
    ("opera", "Opera", {"names": ["opera"], "exe": ["/opera/"]},
     [".config/opera", "snap/opera/current/.config/opera"],
     [".cache/opera", "snap/opera/common/.cache/opera"]),
]
FIREFOX_GUARD = {"names": ["firefox", "firefox-bin", "firefox-esr"], "exe": ["firefox"]}
FIREFOX_PROFILES = [".mozilla/firefox", "snap/firefox/common/.mozilla/firefox",
                    ".var/app/org.mozilla.firefox/.mozilla/firefox"]
FIREFOX_CACHES = [".cache/mozilla/firefox", "snap/firefox/common/.cache/mozilla/firefox",
                  ".var/app/org.mozilla.firefox/cache/mozilla/firefox"]

# GPU / shader caches Chromium keeps next to the profiles, and inside each profile.
CHROMIUM_ROOT_CACHES = ("GrShaderCache", "ShaderCache", "GraphiteDawnCache", "component_crx_cache")
CHROMIUM_PROFILE_CACHES = ("GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache")
CHROMIUM_HISTORY = ("History", "History-journal", "Visited Links", "Top Sites", "Top Sites-journal",
                    "Shortcuts", "Shortcuts-journal", "Network Action Predictor",
                    "Network Action Predictor-journal")
CHROMIUM_COOKIES = ("Cookies", "Cookies-journal", "Network/Cookies", "Network/Cookies-journal")


def _dirs(home: str, rels) -> list[str]:
    out, seen = [], set()
    for rel in rels:
        p = os.path.join(home, rel)
        if os.path.isdir(p) and not os.path.islink(p):
            real = os.path.realpath(p)
            if real not in seen:
                seen.add(real)
                out.append(p)
    return out


def chromium_profiles(root: str) -> list[str]:
    """Profile folders (Default, Profile 1, ...) inside a Chromium config root."""
    out = []
    try:
        with os.scandir(root) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False) and os.path.isfile(os.path.join(e.path, "Preferences")):
                    out.append(e.path)
    except OSError:
        pass
    return sorted(out)


def firefox_profiles(home: str) -> list[str]:
    out = []
    for root in _dirs(home, FIREFOX_PROFILES):
        for p in sorted(glob.glob(os.path.join(root, "*"))):
            if os.path.isdir(p) and not os.path.islink(p) and (
                    os.path.isfile(os.path.join(p, "places.sqlite")) or os.path.isfile(os.path.join(p, "prefs.js"))):
                out.append(p)
    return out


def _existing(paths) -> list[str]:
    return [p for p in paths if os.path.lexists(p) and not os.path.islink(p)]


def _size(paths) -> int:
    return sum(disk_usage(p) for p in paths)


# ---- browsers ---------------------------------------------------------------------

def _browser_items(home: str, bid: str, name: str, guard: dict, cache_dirs: list[str],
                   history: list[str], cookies: list[str], history_op: dict | None = None,
                   history_size: int | None = None) -> list[Item]:
    g = dict(guard, app=name)
    items = []
    if cache_dirs:
        items.append(Item(
            id=f"browser-cache:{bid}", category=CAT_BROWSERS, title=f"{name} cache", size=_size(cache_dirs),
            safety=S, preselect=True,
            why=f"Copies of web pages, images and scripts {name} saved so sites load faster. "
                "Your history, passwords, bookmarks and logins are not touched.",
            restore=f"{name} downloads them again as you browse. Sites may load a little slower at first.",
            where=", ".join(tilde(p, home) for p in cache_dirs[:2]) + (" …" if len(cache_dirs) > 2 else ""),
            action=Action("empty_dirs", paths=cache_dirs, guard=g),
        ))
    if history or history_op:
        action = (Action("user_op", paths=history, op=history_op, guard=g) if history_op
                  else Action("delete_paths", paths=history, guard=g))
        items.append(Item(
            id=f"browser-history:{bid}", category=CAT_PRIVACY, title=f"{name} browsing history",
            size=history_size if history_size is not None else _size(history), safety=R, always_show=True,
            why=f"The list of sites you visited in {name}, and its suggestions based on them. "
                "Bookmarks, passwords and open tabs are kept.",
            restore="Can't be restored. Sites you visit from now on are remembered again.",
            where=", ".join(sorted({tilde(os.path.dirname(p), home) for p in history}))[:200],
            action=action,
        ))
    if cookies:
        items.append(Item(
            id=f"browser-cookies:{bid}", category=CAT_PRIVACY, title=f"{name} cookies", size=_size(cookies),
            safety=R, always_show=True, warning=f"Removing {name} cookies signs you out of websites.",
            why="Small files websites store to recognise you: logins, settings and trackers.",
            restore="Can't be restored. You'll need to sign in to websites again.",
            where=", ".join(sorted({tilde(os.path.dirname(p), home) for p in cookies}))[:200],
            action=Action("delete_paths", paths=cookies, guard=g),
        ))
    return items


def scan_browsers(ctx):
    home = ctx.home
    items = []
    for bid, name, guard, configs, caches in CHROMIUMS:
        roots = _dirs(home, configs)
        cache_dirs = _dirs(home, caches)
        history, cookies = [], []
        for root in roots:
            cache_dirs += _existing(os.path.join(root, c) for c in CHROMIUM_ROOT_CACHES)
            for prof in chromium_profiles(root):
                cache_dirs += _existing(os.path.join(prof, c) for c in CHROMIUM_PROFILE_CACHES)
                history += _existing(os.path.join(prof, h) for h in CHROMIUM_HISTORY)
                cookies += _existing(os.path.join(prof, c) for c in CHROMIUM_COOKIES)
        items += _browser_items(home, bid, name, guard, cache_dirs, history, cookies)

    profiles = firefox_profiles(home)
    places = [os.path.join(p, "places.sqlite") for p in profiles if os.path.isfile(os.path.join(p, "places.sqlite"))]
    forms = _existing(os.path.join(p, f) for p in profiles for f in ("formhistory.sqlite",))
    cookies = _existing(os.path.join(p, f) for p in profiles
                        for f in ("cookies.sqlite", "cookies.sqlite-wal", "cookies.sqlite-shm"))
    op = {"op": "firefox_history", "profiles": [os.path.dirname(p) for p in places]} if places else None
    items += _browser_items(home, "firefox", "Firefox", FIREFOX_GUARD, _dirs(home, FIREFOX_CACHES),
                            places + forms, cookies, history_op=op,
                            history_size=_size(forms) + sum(_firefox_history_estimate(p) for p in places))
    return items, []


def _firefox_history_estimate(places: str) -> int:
    """History is most of places.sqlite; bookmarks are small. Count a share of it."""
    try:
        return int(os.stat(places).st_blocks * 512 * 0.8)
    except OSError:
        return 0


# ---- Electron and other Chromium-based desktop apps ---------------------------------------

ELECTRON_CACHES = ("Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache",
                   "GrShaderCache", "ShaderCache", "CachedData", "CachedExtensionVSIXs",
                   "Service Worker/CacheStorage", "Service Worker/ScriptCache", "logs", "Crashpad/completed")
# Folder in ~/.config -> (display name, process names)
ELECTRON_NAMES = {
    "Code": ("Visual Studio Code", ["code"]), "Code - Insiders": ("VS Code Insiders", ["code-insiders"]),
    "VSCodium": ("VSCodium", ["codium"]), "Cursor": ("Cursor", ["cursor"]), "Windsurf": ("Windsurf", ["windsurf"]),
    "Slack": ("Slack", ["slack"]), "discord": ("Discord", ["discord"]), "Signal": ("Signal", ["signal-desktop"]),
    "obsidian": ("Obsidian", ["obsidian"]), "Microsoft Teams - Preview": ("Microsoft Teams", ["teams"]),
    "teams-for-linux": ("Teams for Linux", ["teams-for-linux"]), "Element": ("Element", ["element-desktop"]),
    "Postman": ("Postman", ["postman"]), "notion-app": ("Notion", ["notion-app"]), "zoom": ("Zoom", ["zoom"]),
    "1Password": ("1Password", ["1password"]), "Bitwarden": ("Bitwarden", ["bitwarden"]),
    "Claude": ("Claude", ["claude"]), "GitHub Desktop": ("GitHub Desktop", ["github-desktop"]),
}
BROWSER_CONFIG_NAMES = {"google-chrome", "chromium", "BraveSoftware", "microsoft-edge", "vivaldi", "opera"}


def find_electron_apps(home: str) -> list[tuple[str, str, list[str]]]:
    """[(folder name, config folder, cache folders)] for apps built on Electron/Chromium."""
    found = []
    roots = [os.path.join(home, ".config")] + sorted(glob.glob(os.path.join(home, ".var/app/*/config")))
    for root in roots:
        try:
            entries = sorted(os.scandir(root), key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            if e.name in BROWSER_CONFIG_NAMES or not e.is_dir(follow_symlinks=False):
                continue
            d = e.path
            is_chromium = os.path.isdir(os.path.join(d, "Code Cache")) or (
                os.path.isdir(os.path.join(d, "Cache")) and os.path.isdir(os.path.join(d, "GPUCache")))
            if not is_chromium:
                continue
            caches = _existing(os.path.join(d, c) for c in ELECTRON_CACHES)
            caches = [c for c in caches if os.path.isdir(c)]
            if caches:
                found.append((e.name, d, caches))
    return found


def scan_app_caches(ctx):
    home = ctx.home
    items = []
    for folder, cfg, caches in find_electron_apps(home):
        low = folder.lower()
        guess = sorted({low, low.replace(" ", "-"), low.replace(" ", ""), low.split(" ")[0], low.split("-")[0]})
        name, procs = ELECTRON_NAMES.get(folder, (folder, guess))
        items.append(Item(
            id=f"electron:{tilde(cfg, home)}", category=CAT_BROWSERS, title=f"{name} cache", size=_size(caches),
            safety=S, preselect=True,
            why=f"{name} is built on web technology and keeps a browser-style cache of its interface, "
                "images and compiled code, plus old logs. Your settings and data are not touched.",
            restore=f"{name} rebuilds it the next time it starts.",
            where=tilde(cfg, home), action=Action("empty_dirs", paths=caches, guard={"app": name, "names": procs}),
        ))
    claimed = _claimed_cache_dirs(home)
    for spec in APP_CACHES:
        cid, rel, title, safety, why, restore = spec
        p = os.path.join(home, rel)
        if os.path.isdir(p) and not os.path.islink(p):
            items.append(Item(
                id=f"appcache:{cid}", category=CAT_BROWSERS, title=title, size=disk_usage(p), safety=safety,
                preselect=safety is S, why=why, restore=restore, where=tilde(p, home),
                action=Action("empty_dirs", paths=[p]),
            ))
    items += _other_caches(home, claimed)
    return items, []


# Known caches outside the developer list: (id, path, title, safety, why, restore)
APP_CACHES = [
    ("spotify", ".cache/spotify", "Spotify cache", S,
     "Songs and artwork Spotify saved while streaming. Downloaded playlists are kept elsewhere.",
     "Spotify streams them again as you listen."),
    ("spotify-snap", "snap/spotify/common/.cache/spotify", "Spotify cache (snap)", S,
     "Songs and artwork Spotify saved while streaming.", "Spotify streams them again as you listen."),
    ("mesa", ".cache/mesa_shader_cache", "Graphics shader cache", S,
     "Compiled graphics shaders for your GPU, from games and apps.", "Recompiled the next time each app runs."),
    ("mesa-db", ".cache/mesa_shader_cache_db", "Graphics shader cache (database)", S,
     "Compiled graphics shaders for your GPU, from games and apps.", "Recompiled the next time each app runs."),
    ("nvidia-gl", ".cache/nvidia/GLCache", "NVIDIA shader cache", S,
     "Compiled OpenGL shaders from the NVIDIA driver.", "Recompiled the next time each app runs."),
    ("cuda", ".nv/ComputeCache", "CUDA compute cache", S,
     "Compiled CUDA kernels from the NVIDIA driver.", "Recompiled on next use."),
    ("steam-shaders", ".local/share/Steam/steamapps/shadercache", "Steam shader cache", S,
     "Pre-compiled shaders Steam keeps for each game.", "Steam downloads or rebuilds them before a game starts."),
    ("jetbrains", ".cache/JetBrains", "JetBrains IDE caches", R,
     "Indexes and caches from IntelliJ, PyCharm, WebStorm and other JetBrains IDEs, including old versions.",
     "The IDE re-indexes your projects when you next open them, which takes a few minutes."),
    ("tracker", ".cache/tracker3", "Desktop search index", R,
     "The index GNOME uses to search your files.", "Rebuilt in the background, which takes a while."),
]

# Folders in ~/.cache already covered elsewhere (developer caches, browsers, thumbnails).
_CLAIMED_CACHE_NAMES = {"thumbnails", "mozilla", "google-chrome", "chromium", "BraveSoftware",
                        "microsoft-edge", "vivaldi", "opera", "reclaim"}


def _claimed_cache_dirs(home: str) -> set[str]:
    from .user import CACHES
    names = set(_CLAIMED_CACHE_NAMES)
    for spec in CACHES + APP_CACHES:
        rel = spec[1]
        if rel.startswith(".cache/"):
            names.add(rel.split("/")[1])
    return names


def _other_caches(home: str, claimed: set[str]) -> list[Item]:
    """Every other folder in ~/.cache, and the caches of Flatpak and snap apps.
    Listed for review: apps should rebuild them, but some are slow to."""
    cands = []
    cache = os.path.join(home, ".cache")
    try:
        for e in os.scandir(cache):
            if e.is_dir(follow_symlinks=False) and e.name not in claimed:
                cands.append((f"cache-other:{e.name}", e.name, e.path, ""))
    except OSError:
        pass
    flatpak_browser = {"org.mozilla.firefox", "com.google.Chrome", "org.chromium.Chromium", "com.brave.Browser",
                       "com.microsoft.Edge", "com.vivaldi.Vivaldi"}
    for p in sorted(glob.glob(os.path.join(home, ".var/app/*/cache"))):
        app = os.path.basename(os.path.dirname(p))
        if app not in flatpak_browser and os.path.isdir(p) and not os.path.islink(p):
            cands.append((f"cache-flatpak:{app}", app, p, " (Flatpak)"))
    for p in sorted(glob.glob(os.path.join(home, "snap/*/common/.cache"))):
        app = p.split(os.sep)[-3]
        if app not in ("firefox", "chromium", "brave", "opera", "spotify") and os.path.isdir(p) and not os.path.islink(p):
            cands.append((f"cache-snap:{app}", app, p, " (snap)"))

    def one(c):
        iid, name, path, kind = c
        return Item(
            id=iid, category=CAT_BROWSERS, title=f"{name} cache{kind}", size=disk_usage(path), safety=R,
            why=f"Temporary files the app “{name}” keeps to work faster. Apps are expected to rebuild "
                "their cache, but some will be slower, or download things again, the first time.",
            restore="The app recreates what it needs. Close the app first if it's running.",
            where=tilde(path, home), action=Action("empty_dirs", paths=[path]),
        )
    with ThreadPoolExecutor(max_workers=6) as ex:
        return list(ex.map(one, cands))


# ---- other privacy items ------------------------------------------------------------------

def scan_privacy(ctx):
    home = ctx.home
    items = []
    recent = os.path.join(home, ".local", "share", "recently-used.xbel")
    if os.path.isfile(recent) and not os.path.islink(recent):
        items.append(Item(
            id="recent-files", category=CAT_PRIVACY, title="Recently opened files list", size=disk_usage(recent),
            safety=R, always_show=True,
            why="The list behind “Recent” in Files and the file pickers of apps. The files themselves are not touched.",
            restore="Can't be restored. Files you open from now on are listed again.",
            where=tilde(recent, home), action=Action("delete_paths", paths=[recent]),
        ))
    return items, []


SCANNERS = [scan_browsers, scan_app_caches, scan_privacy]
