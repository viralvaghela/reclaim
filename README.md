<div align="center">

# Reclaim

**See everything. Clean only what's safe.**

A free, open-source disk cleaner for Ubuntu that finds the gigabytes your system and your
tools quietly pile up, explains every item, and only removes what's safe.

[![Watch the trailer](docs/media/trailer-poster.jpg)](docs/media/reclaim-trailer.mp4)

<sub>▶ <a href="docs/media/reclaim-trailer.mp4">Watch the 72-second trailer</a> (made from the real app UI)</sub>

Made by **[Viral Vaghela](https://github.com/viralvaghela)** · Instagram [**@Viral_Codes**](https://instagram.com/Viral_Codes)

![MIT](https://img.shields.io/badge/license-MIT-6ee7b7) ![Ubuntu 24.04+](https://img.shields.io/badge/Ubuntu-24.04%2B-E95420) ![GTK 4](https://img.shields.io/badge/GTK-4%20%2B%20libadwaita-4a86cf) ![Python 3](https://img.shields.io/badge/Python-3-3776ab) ![No network](https://img.shields.io/badge/network-none-555)

</div>

---

## The problem

Sooner or later every Linux user meets **"Low Disk Space"**. The space didn't go to your files. It went to
things you never asked for:

- **Old snap revisions** kept after every update, **old kernels**, `.deb` files apt never deleted
- **Logs** and **crash dumps** that grow for months
- **Browser and app caches**: Chrome, Firefox, VS Code, Slack, Spotify, …
- **Developer junk** most cleaners don't know exists: Gradle, npm, pip, Cargo and Go caches,
  `node_modules` and virtualenvs of projects you abandoned, Docker build cache, Android emulators

It's scattered over dozens of places (`/var/lib/snapd`, `/var/log/journal`, `~/.gradle`, `~/.npm`,
`~/code/*/node_modules`, `/var/lib/docker`, …). Cleaning it by hand means a dozen different commands,
and **one wrong `rm -rf` can take your files with it**.

## How Reclaim solves it

1. **Scan everything.** One scan covers the system, your home folder, browsers, dev tools, projects and
   Docker. A living 3D planet of dust shows what fills your disk, coloured by category.
2. **Know what each item is.** Every item says *what it is*, *why it's safe*, and *how to get it back*.
   Safe items are ticked for you; things you might want (recent projects, AI models, Trash) are listed
   for review but never ticked.
3. **Clean only what's safe.** One click. System items need your password once, through a small helper
   that can only do a fixed list of checked operations.

<p align="center"><img src="docs/screenshots/clean.png" width="88%" alt="Reclaim: ready to clean"></p>

## What it finds

| Category | What it finds |
|---|---|
| Old app versions | Snap revisions kept after updates |
| Unused packages | Old kernels, `apt autoremove` leftovers, downloaded `.deb` files, unused Flatpak runtimes, config left by removed packages |
| Logs & crash reports | Old journald logs (newest 200 MB kept), old rotated logs in `/var/log`, `/var/crash`, systemd coredumps |
| Browser & app caches | Firefox, Chrome, Chromium, Brave, Edge, Vivaldi, Opera (deb, snap and Flatpak); Electron apps (VS Code, Slack, Discord, Obsidian, Signal, …); Spotify, shader caches, JetBrains; every other app's `~/.cache`, Flatpak and snap caches |
| Developer caches | pip, uv, Poetry, npm, pnpm, Yarn, Bun, Deno, Go, Cargo, Gradle, Maven, conda, Bazel, sccache, Hugging Face, PyTorch, Ollama, LM Studio, Playwright, … |
| Project build folders | `node_modules`, Rust `target/`, Python virtualenvs, with "last touched" dates |
| Containers | Docker build cache, stopped containers, unused images (never volumes) |
| Android emulators | AVDs, with "last used" dates |
| Trash & thumbnails | Trash on every drive, installers and old downloads (to the Trash), thumbnails |
| Privacy | Browser history (Firefox history cleared **without losing bookmarks**), cookies, the recent files list. Never pre-selected |

## Everything else your disk needs

- **Space**: a clickable map of your home folder (treemap or rings).
- **Large files**: a sortable table plus a size-vs-last-opened chart, to spot what's big and forgotten.
- **Duplicates**: matched by content, keeping the oldest or newest copy. One copy always stays, and
  hashes are cached so the next search is fast.
- **Similar photos**: resized copies, re-saved JPEGs and edits, found by what they show (a perceptual
  hash). Compare previews and keep the best quality.
- **Clutter**: empty folders, empty files and broken shortcuts. Code projects and intentional files are
  left alone.
- **Apps**: uninstall snap, Flatpak, apt and AppImage apps, with size and last use. Apps your desktop
  needs are marked System. Data left behind by removed apps shows up as leftovers.
- **Startup apps**: turn login apps on or off. System entries get a per-user override, and the system
  file is never changed.
- **Drive health**: each drive's SMART status and temperature, read through udisks (no password needed),
  with a clear warning to back up if a drive reports problems.
- **Growth insights**: what grew since last week, e.g. "Developer caches +3.2 GB".
- **Low-space guard**: an optional hourly check that warns you before Ubuntu's "Low Disk Space" does.
- **History**: free space over time and what each cleanup freed.
- **Schedule**: a weekly check that notifies you, plus optional automatic cleaning of caches that
  rebuild themselves.
- **Share your cleanup**: after cleaning, one click saves a 1200×630 card ("I just reclaimed 43.4 GB") to
  Pictures, ready for X, Reddit or LinkedIn.
- **Search everything** with Ctrl K: pages, actions, items, files and apps.

| | |
|---|---|
| ![Category details](docs/screenshots/category.png) | ![Browser & app caches](docs/screenshots/browsers.png) |
| ![Similar photos](docs/screenshots/similar.png) | ![Apps](docs/screenshots/apps.png) |
| ![Startup apps](docs/screenshots/startup.png) | ![Space](docs/screenshots/space.png) |

## Safe by design

- **Nothing is deleted until you confirm.**
- **Pre-selected** means regenerated automatically (caches, old snap revisions), or untouched for 30+ days
  *and* exactly rebuildable (a lockfile or requirements file exists). Everything else is for review.
- **Your secrets are off-limits.** Files are only removed inside your home folder, never under `.ssh`,
  `.gnupg` or keyrings, never by following a symlink, and never inside installed apps.
- **Browsers must be closed.** Browser and app data is only cleaned while that app is closed. Reclaim checks
  when it scans and again right before cleaning.
- **Your files go to the Trash.** Large files, duplicates, similar photos, clutter, leftovers and installers
  are moved to the freedesktop.org Trash, so the Files app can restore them.
- **A root helper that says no.** System items go through `reclaim/helper.py` (one `pkexec` prompt), which
  runs only a fixed list of operations and re-checks each one against the live system. It removes a
  package only if apt says nothing needs it, never the running kernel, and an app only if apt would remove
  nothing but that app. It stops if a previous install was interrupted, and never purges boot,
  disk-unlock or network configuration.
- **No network.** The interface can only load its own files, under a strict Content-Security-Policy.

## How it compares

A rough guide, based on each project's documentation; the other tools do plenty Reclaim doesn't.


|  | BleachBit | Stacer | Sweeper | Czkawka | **Reclaim** |
|---|:-:|:-:|:-:|:-:|:-:|
| System junk (snaps, kernels, apt, logs) | partly | partly | – | – | **✓** |
| Browser & app caches, privacy | ✓ | partly | ✓ | – | **✓** |
| Developer caches & old project folders | – | – | – | – | **✓** |
| Docker, Android emulators | – | – | – | – | **✓** |
| Duplicates, similar photos, empty folders, broken links | – | – | – | ✓ | **✓** |
| Uninstall apps (snap, Flatpak, apt, AppImage) + leftovers | – | partly | – | – | **✓** |
| Startup apps | – | ✓ | – | – | **✓** |
| Explains every item and how to get it back | – | – | – | – | **✓** |
| Safe pre-selection, Trash for personal files | partly | – | – | partly | **✓** |

## Install

**One line:**

```sh
curl -fsSL https://raw.githubusercontent.com/viralvaghela/reclaim/main/install.sh | sh
```

**One click:** download `reclaim_1.0.0_all.deb` from the
[latest release](https://github.com/viralvaghela/reclaim/releases/latest) and double-click it. App Center opens
with an **Install** button. Or from a terminal:

```sh
sudo apt install ./reclaim_1.0.0_all.deb     # installs dependencies too
reclaim                                      # or open Reclaim from the app menu
sudo apt remove reclaim                      # uninstall
```

Needs Ubuntu 24.04 or newer (Python 3, GTK 4, libadwaita and WebKitGTK 6.0, all from the Ubuntu archive).

**From source:**

```sh
git clone https://github.com/viralvaghela/reclaim.git && cd reclaim
bin/reclaim                      # run without installing
scripts/install-local.sh         # or install just for you, in ~/.local (adds an app menu entry)
```

**Build the .deb yourself:** `packaging/build-deb.sh` writes `dist/reclaim_<version>_all.deb`.

To keep Reclaim out of a folder (test fixtures, backups), put an empty `.reclaim-ignore` file in it.

### Command line

```sh
bin/reclaim scan                         # list what can be cleaned
bin/reclaim clean --selected             # clean the pre-selected items
bin/reclaim clean --category caches browsers   # just developer and browser caches
bin/reclaim clean --id cache:npm trash   # clean specific items
bin/reclaim notify                       # what the weekly check runs (cleans only if auto-clean is on)
```

Keyboard: Ctrl K search · Ctrl R scan · Alt 1–5 switch tabs · Ctrl , settings · ↑↓ move · Space mark ·
Enter details · Ctrl A mark all · right-click for item menus.

## Try it on fake data

```sh
./test-mode.sh            # builds a fake home folder full of junk (first time), resets it, opens the app on it
./test-mode.sh --keep     # open without resetting
./test-mode.sh --new      # rebuild the fake data from scratch
```

Test mode works only inside `testdata/main` and skips system items. The Apps page still shows your real
apps, so uninstalling there is **simulated**: the same safety checks run, and nothing is removed. The fake
home includes traps that must survive every clean: a symlinked `node_modules` pointing at Documents, a
`target/` folder that isn't a Rust project, an Electron app's bundled `node_modules`, and a fake `.ssh` key.

## Development

```sh
/usr/bin/python3 -m pytest tests                       # unit tests
bin/reclaim --home testdata/main clean --selected -y   # clean the fake home
scripts/check_testdata.py                              # PASS/FAIL: the right things removed, everything else kept
scripts/reset_testdata.sh                              # restore the fake home from its backup
xvfb-run -a /usr/bin/python3 scripts/screenshots.py /tmp/shots   # screenshot every page, headless
```

Set `RECLAIM_DEBUG=1` to enable the web inspector.

```
reclaim/
  model.py         Item / Action / Context / categories
  parsers.py       pure parsers for snap, apt, flatpak, docker, journalctl output
  scanners/        system.py (needs root to clean), user.py (home folder),
                   browsers.py (browsers, Electron apps, other app caches, privacy)
  engine.py        runs scanners in parallel, performs cleanup
  helper.py        root helper (whitelisted operations only)
  userops.py       checked user-level operations (Firefox history, other drives' Trash)
  storage.py       drives, folder sizes, large files, duplicates, Trash
  finders.py       clutter (empty folders/files, broken links) and similar images
  apps.py          snap/Flatpak/apt/AppImage apps, leftovers, startup apps
  settings.py, history.py   JSON in ~/.config/reclaim and ~/.local/share/reclaim
  api.py           everything the UI may call (whitelist), UI-independent
  app.py           native window + WebKitGTK + JS<->Python bridge
  webui/           the interface: plain HTML/CSS/JS, no build step, no network
  cli.py           command line
```

## Roadmap

- Flatpak packaging (host access via `flatpak-spawn --host`) and a `.deb` with the polkit policy
- Replace duplicates with reflinks on Btrfs/XFS: frees the space and keeps every path
- Duplicate folders, similar videos and same-music detection
- Disk health (SMART) on the drive chip

## Credits

Reclaim is created and maintained by **Viral Vaghela**.

- GitHub: [@viralvaghela](https://github.com/viralvaghela) · repository: [github.com/viralvaghela/reclaim](https://github.com/viralvaghela/reclaim)
- Instagram: [@Viral_Codes](https://instagram.com/Viral_Codes)

Found it useful? Star the repo, and share the trailer.

## License

MIT. See [LICENSE](LICENSE).
