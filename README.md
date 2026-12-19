# Reclaim

Find and safely clean the junk that fills up Ubuntu disks, including the
developer junk other cleaners don't know about.

| Category | What it finds |
|---|---|
| Old app versions | Snap revisions kept after updates |
| Unused packages | Old kernels, `apt autoremove` leftovers, downloaded `.deb` files, unused Flatpak runtimes |
| Logs & crash reports | Old journald logs (newest 200 MB kept), `/var/crash` |
| Developer caches | pip, uv, npm, Yarn, Go, Cargo, Gradle, Maven, Hugging Face, PyTorch, Playwright, … |
| Project build folders | `node_modules`, Rust `target/`, Python virtualenvs, with "last touched" dates |
| Containers | Docker build cache, stopped containers, unused images (never volumes) |
| Android emulators | AVDs, with "last used" dates |
| Trash & thumbnails | |

Every item says **what it is, why it's safe, and how to get it back**.

## Safety rules

- Nothing is deleted until you confirm.
- **Pre-selected** items are either regenerated automatically (caches, old
  snap revisions) or haven't been touched in 30+ days *and* can be rebuilt
  exactly (a lockfile or requirements file exists).
- **Review** items are listed but not ticked: recent projects, venvs with no
  requirements file, Hugging Face models, Trash, stopped containers.
- User files are deleted only inside your home folder, never under `.ssh`,
  `.gnupg` or keyrings, never by following a symlink, and never inside
  installed apps (e.g. Electron `resources/app/node_modules`).
- System items go through a small root helper (`reclaim/helper.py`, run with
  `pkexec`, one password prompt). It runs **only** six fixed operations and
  re-checks each against the live system. For example, it removes a package only if
  `apt` itself says nothing needs it, and never the running kernel.

## Features

![Clean](docs/screenshots/clean.png)

- **Clean.** A living 3D planet made of dust, whose colours are what fills your disk. Scanning assembles it,
  ticking a category lights its continent up, and cleaning pulls the dust into the core. One big number,
  one button. A strip of categories along the bottom opens each one as a **treemap + list** with
  what-it-is / how-to-get-it-back details for every item.
- **Space.** A map of your home folder (treemap, or rings) that you click through, with a folder list,
  Show in Files and Move to Trash.
- **Files.** Large files as a sortable table with a size-vs-last-opened chart ("big & forgotten"), and
  content-based **duplicates** with keep-oldest/newest and one copy always kept.
- **Apps.** An uninstaller for snap and Flatpak apps with real icons, app + data size and last use, plus
  **leftovers**: data that removed apps left in `~/snap` and `~/.var/app`. Snap removal keeps snapd's
  automatic data snapshot.
- **History.** Free space over time, space freed per cleanup, activity log.
- **Settings.** Dark / Light / Black themes, six accents, reduce motion, staleness thresholds, excluded
  folders, hidden items, and a weekly reminder that only notifies.
- **Search everything** with Ctrl K: pages, actions, cleanup items, files, apps.

| | |
|---|---|
| ![Category](docs/screenshots/category.png) | ![Space](docs/screenshots/space.png) |
| ![Apps](docs/screenshots/apps.png) | ![Files](docs/screenshots/files.png) |

Personal files (Large files, Duplicates, Space, leftovers) always go to the **Trash**, following the
freedesktop.org spec, so the Files app can restore them.

## Run

Needs Ubuntu 24.04+ with Python 3, GTK and WebKitGTK, all installed by default. It uses
GTK 4 + libadwaita + WebKit 6.0 when `gir1.2-webkit-6.0` is installed, and otherwise
GTK 3 + WebKit2 4.1.

```sh
bin/reclaim                 # open the app
bin/reclaim scan            # list what can be cleaned
bin/reclaim clean --selected            # clean the pre-selected items
bin/reclaim clean --id cache:npm trash  # clean specific items
bin/reclaim notify          # what the weekly reminder runs (never deletes)
scripts/install-local.sh    # install to ~/.local (adds an app menu entry)
```

Set `RECLAIM_DEBUG=1` to enable the web inspector.

The window draws its own title bar but behaves natively. Drag it to move the
window, double-click to maximize, and right-click for the window menu. The
window buttons follow your desktop's button layout setting, and the edges
still resize. Nothing in the app can be text-selected, zoomed or dragged like
a web page.

Keyboard: Ctrl K search everything · Ctrl R scan · Alt 1–5 switch tabs ·
Ctrl , settings · ↑↓ move in lists · Space mark · Enter details · Ctrl A mark all ·
right-click for item menus.

## Test without touching your real files

```sh
scripts/make_testdata.py    # once: creates testdata/backup (master) + testdata/main (working copy)
bin/reclaim --home testdata/main            # app in TEST MODE on the fake home (all pages work)
bin/reclaim --home testdata/main clean --selected -y
scripts/check_testdata.py   # PASS/FAIL: right things removed, everything else kept
scripts/reset_testdata.sh   # restore testdata/main from backup (fast, restores file ages via times.json)
/usr/bin/python3 -m pytest tests
```

`--home` mode skips all system items (snaps, apt, logs, Docker), so nothing
outside the test folder is touched. The fake home includes traps: a symlinked
`node_modules` pointing at Documents, a `target/` folder that isn't a Rust
project, an Electron app's bundled `node_modules`, and a fake `.ssh` key.

## Layout

```
reclaim/
  model.py         Item / Action / Context / categories
  parsers.py       pure parsers for snap, apt, flatpak, docker, journalctl output
  scanners/        system.py (needs root to clean) and user.py (home folder)
  engine.py        runs scanners in parallel, performs cleanup
  helper.py        root helper (whitelisted operations only)
  storage.py       drives, folder sizes (du), large files, duplicates, Trash
  apps.py          snap/Flatpak apps (icons, sizes, last use) and leftovers
  settings.py, history.py   JSON in ~/.config/reclaim and ~/.local/share/reclaim
  api.py           everything the UI may call (whitelist), UI-independent
  app.py           native window + WebKitGTK + JS<->Python bridge
  webui/           the interface: plain HTML/CSS/JS, no build step, no network
    js/planet.js   the particle planet (Canvas 2D, no libraries)
    js/charts.js   treemap, sunburst, area, bar and scatter charts
  cli.py           command line
```

The page can only load files from `webui/` (navigation policy plus a strict
Content-Security-Policy). It never touches the network.

## Ideas for next versions

- Flatpak packaging (needs host access via `flatpak-spawn --host`)
- Install the polkit policy and helper under `/usr/libexec` in a `.deb`
- More scanners: JetBrains caches, old Xcode-like SDKs, Ollama models, `~/.cache` apps
- "Remind me monthly" notification
