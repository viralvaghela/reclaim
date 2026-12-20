"""Junk inside the home folder: developer caches, project build folders,
Docker leftovers, Android emulators, trash and thumbnails."""
from __future__ import annotations

import glob
import os
import shutil
from concurrent.futures import ThreadPoolExecutor

from .. import parsers as P
from ..model import (CAT_CACHES, CAT_CONTAINERS, CAT_EMULATORS, CAT_PERSONAL,
                     CAT_PROJECTS, Action, Item, Safety)
from ..util import IGNORE_MARKER, ago, days_since, disk_usage, last_activity, run, tilde

STALE_DAYS = 30
AVD_STALE_DAYS = 90
MAX_DEPTH = 8

S, R = Safety.SAFE, Safety.REVIEW

# (id, path relative to home, title, safety, what it is, how to get it back)
CACHES = [
    ("pip", ".cache/pip", "pip download cache", S,
     "Python packages pip downloaded before, kept to speed up future installs.", "pip downloads them again when needed."),
    ("uv", ".cache/uv", "uv cache", S,
     "Package cache for the uv Python tool.", "uv downloads packages again when needed."),
    ("npm", ".npm/_cacache", "npm cache", S,
     "JavaScript packages npm downloaded before.", "npm downloads them again when needed."),
    ("yarn", ".cache/yarn", "Yarn cache", S,
     "JavaScript packages Yarn downloaded before.", "Yarn downloads them again when needed."),
    ("yarn-berry", ".yarn/berry/cache", "Yarn (Berry) cache", S,
     "JavaScript packages Yarn downloaded before.", "Yarn downloads them again when needed."),
    ("go-build", ".cache/go-build", "Go build cache", S,
     "Compiled Go packages, reused to speed up builds.", "Rebuilt automatically on the next build."),
    ("cargo-cache", ".cargo/registry/cache", "Cargo downloaded crates", S,
     "Rust crates Cargo downloaded before.", "Cargo downloads them again when needed."),
    ("cargo-src", ".cargo/registry/src", "Cargo unpacked crate sources", S,
     "Unpacked copies of downloaded Rust crates.", "Unpacked again automatically on the next build."),
    ("gradle", ".gradle/caches", "Gradle caches", S,
     "Downloaded dependencies and build caches for Gradle/Android builds.", "Gradle downloads them again on the next build."),
    ("ccache", ".cache/ccache", "ccache compiler cache", S,
     "Cached C/C++ compilation results.", "Rebuilt automatically."),
    ("node-gyp", ".cache/node-gyp", "node-gyp headers", S,
     "Node.js headers used to build native modules.", "Downloaded again when needed."),
    ("electron", ".cache/electron", "Electron downloads", S,
     "Electron runtime downloads used by JavaScript projects.", "Downloaded again when needed."),
    ("pre-commit", ".cache/pre-commit", "pre-commit hook environments", S,
     "Environments for git pre-commit hooks.", "Recreated on the next commit."),
    ("maven", ".m2/repository", "Maven local repository", R,
     "Java libraries downloaded by Maven.", "Downloaded again on the next build. Offline builds will fail until then."),
    ("huggingface", ".cache/huggingface", "Hugging Face models & datasets", R,
     "AI models and datasets downloaded by Python libraries. Often many GB.", "Downloaded again on next use, which can be a large download."),
    ("torch", ".cache/torch", "PyTorch model downloads", R,
     "Pretrained models downloaded by PyTorch.", "Downloaded again on next use."),
    ("playwright", ".cache/ms-playwright", "Playwright browsers", R,
     "Browser builds used for automated web testing.", "Run: npx playwright install"),
    ("pnpm", ".local/share/pnpm/store", "pnpm store", S,
     "JavaScript packages pnpm downloaded, shared between projects.",
     "pnpm downloads them again on the next install. Projects need a fresh pnpm install."),
    ("bun", ".bun/install/cache", "Bun cache", S,
     "JavaScript packages Bun downloaded before.", "Bun downloads them again when needed."),
    ("deno", ".cache/deno", "Deno cache", S,
     "Remote modules and compiled code cached by Deno.", "Deno downloads them again when needed."),
    ("poetry", ".cache/pypoetry", "Poetry cache", S,
     "Python packages and metadata Poetry downloaded.", "Poetry downloads them again when needed."),
    ("pipenv", ".cache/pipenv", "Pipenv cache", S,
     "Python packages Pipenv downloaded.", "Pipenv downloads them again when needed."),
    ("composer", ".cache/composer", "Composer cache", S,
     "PHP packages Composer downloaded.", "Composer downloads them again when needed."),
    ("sccache", ".cache/sccache", "sccache compiler cache", S,
     "Cached Rust/C/C++ compilation results.", "Rebuilt automatically."),
    ("bazel", ".cache/bazel", "Bazel output and cache", S,
     "Build outputs and downloaded dependencies from Bazel.", "Rebuilt on the next bazel build (slower)."),
    ("go-mod", "go/pkg/mod", "Go module cache", R,
     "Source code of Go modules your projects depend on.", "Run go mod download, or just build: Go fetches them again."),
    ("pub", ".pub-cache", "Dart / Flutter package cache", R,
     "Packages downloaded by Dart and Flutter.", "Run flutter pub get (or dart pub get) in each project."),
    ("ollama", ".ollama/models", "Ollama models", R,
     "Local AI models you pulled with Ollama. Often many GB each.", "Run ollama pull <model> again (a large download)."),
    ("lmstudio", ".lmstudio/models", "LM Studio models", R,
     "Local AI models downloaded in LM Studio.", "Download them again in LM Studio (a large download)."),
    ("vagrant", ".vagrant.d/boxes", "Vagrant boxes", R,
     "Base images for Vagrant virtual machines.", "Vagrant downloads a box again when a project needs it."),
]


def scan_caches(ctx):
    home = ctx.home
    def one(spec):
        cid, rel, title, safety, why, restore = spec
        path = os.path.join(home, rel)
        if not os.path.isdir(path) or os.path.islink(path):
            return None
        return Item(
            id=f"cache:{cid}", category=CAT_CACHES, title=title, size=disk_usage(path),
            safety=safety, preselect=safety is S, why=why, restore=restore,
            where=tilde(path, home), action=Action("empty_dirs", paths=[path]),
        )
    with ThreadPoolExecutor(max_workers=6) as ex:
        items = [i for i in ex.map(one, CACHES) if i]
    items += _conda_items(home)
    return items, []


CONDA_ROOTS = ("miniconda3", "anaconda3", "miniforge3", "mambaforge", ".conda")


def _unshared_size(path: str) -> int:
    """Bytes in files that aren't hard-linked elsewhere: conda links package
    files into environments, so only these are freed by cleaning."""
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for n in files:
            try:
                st = os.lstat(os.path.join(dirpath, n))
            except OSError:
                continue
            if st.st_nlink == 1:
                total += st.st_blocks * 512
    return total


def _conda_items(home: str) -> list[Item]:
    items = []
    for root in CONDA_ROOTS:
        pkgs = os.path.join(home, root, "pkgs")
        conda = os.path.join(home, root, "bin", "conda")
        if not os.path.isdir(pkgs) or os.path.islink(pkgs) or not os.access(conda, os.X_OK):
            continue
        items.append(Item(
            id=f"cache:conda:{root}", category=CAT_CACHES, title=f"Conda package cache ({root})",
            size=_unshared_size(pkgs), safety=S, preselect=True,
            why="Downloaded package archives and unpacked packages that no conda environment uses.",
            restore="Conda downloads them again when an environment needs them.",
            where=tilde(pkgs, home), action=Action("command", argv=[conda, "clean", "--all", "--yes"]),
        ))
    return items


# ---- project build folders ----------------------------------------------------

RECREATE_FILES = ("requirements.txt", "pyproject.toml", "setup.py", "Pipfile", "uv.lock", "poetry.lock")


def _inside_installed_app(project_dir: str) -> bool:
    """Electron and similar apps ship their dependencies inside the app
    (.../resources/app/node_modules). Deleting those breaks the app."""
    parts = project_dir.split(os.sep)
    return "resources" in parts[:-1] or os.path.basename(project_dir) == "resources"


def find_project_junk(home: str, max_depth: int = MAX_DEPTH, excluded=lambda p: False) -> list[tuple[str, str, str]]:
    """Walk home (skipping hidden folders) -> [(kind, junk_path, project_dir)].

    kind: node (node_modules next to package.json), rust (target next to
    Cargo.toml) or venv (folder containing pyvenv.cfg). Never follows symlinks.
    """
    found = []
    try:
        home_dev = os.stat(home).st_dev
    except OSError:
        return found
    stack = [(home, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            continue
        names = {e.name for e in entries}
        if IGNORE_MARKER in names:
            continue  # the user (or a test fixture) asked Reclaim to stay out
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            n = e.name
            if excluded(e.path):
                continue
            if n == "node_modules":
                if "package.json" in names and not _inside_installed_app(d):
                    found.append(("node", e.path, d))
                continue
            if n == "target" and "Cargo.toml" in names:
                found.append(("rust", e.path, d))
                continue
            if os.path.isfile(os.path.join(e.path, "pyvenv.cfg")):
                found.append(("venv", e.path, d))
                continue
            if n.startswith(".") or (d == home and n == "snap"):
                continue
            try:
                same_fs = e.stat(follow_symlinks=False).st_dev == home_dev
            except OSError:
                continue
            if same_fs and depth + 1 < max_depth:
                stack.append((e.path, depth + 1))
    return found


JS_LOCKFILES = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock")


def _has_lockfile(project: str, home: str, levels: int = 4) -> bool:
    """Lockfile in the project or a parent folder (monorepos keep it at the root)."""
    d = project
    for _ in range(levels + 1):
        if any(os.path.exists(os.path.join(d, f)) for f in JS_LOCKFILES):
            return True
        if os.path.exists(os.path.join(d, ".git")) or d == home or d == os.path.dirname(d):
            return False
        d = os.path.dirname(d)
    return False


def _project_item(home: str, kind: str, path: str, project: str, stale_days: int = STALE_DAYS) -> Item:
    last = last_activity(project)
    stale = days_since(last) >= stale_days
    pname = os.path.basename(project) or project
    where = f"{tilde(path, home)} · project last touched {ago(last)}"
    if kind == "node":
        has_lock = _has_lockfile(project, home)
        return Item(
            id=f"node:{path}", category=CAT_PROJECTS, title=f"node_modules in {pname}",
            size=disk_usage(path), safety=R, preselect=stale and has_lock, where=where,
            why="Installed JavaScript dependencies for this project.",
            restore="Run npm install (or yarn / pnpm install) in the project folder"
                    + ("." if has_lock else ". There's no lockfile, so you may get different versions. Check before deleting."),
            action=Action("delete_paths", paths=[path]),
        )
    if kind == "rust":
        return Item(
            id=f"rust:{path}", category=CAT_PROJECTS, title=f"Rust build output in {pname}",
            size=disk_usage(path), safety=R, preselect=stale, where=where,
            why="Compiled files from cargo build. Usually the biggest folder in a Rust project.",
            restore="Run cargo build in the project folder.",
            action=Action("delete_paths", paths=[path]),
        )
    recreatable = any(os.path.exists(os.path.join(project, f)) for f in RECREATE_FILES)
    return Item(
        id=f"venv:{path}", category=CAT_PROJECTS,
        title=f"Python environment {os.path.basename(path)} in {pname}",
        size=disk_usage(path), safety=R, preselect=stale and recreatable, where=where,
        why="Installed Python packages for this project.",
        restore=("Recreate it with python3 -m venv and reinstall from the project's requirements file."
                 if recreatable else
                 "No requirements file found, so you'd have to remember what was installed. Check before deleting."),
        action=Action("delete_paths", paths=[path]),
    )


def scan_projects(ctx):
    home = ctx.home
    found = find_project_junk(home, excluded=ctx.excluded)
    with ThreadPoolExecutor(max_workers=6) as ex:
        items = list(ex.map(lambda f: _project_item(home, *f, stale_days=ctx.stale_days), found))
    return items, []


# ---- docker -------------------------------------------------------------------

def scan_docker(ctx):
    home = ctx.home
    if not shutil.which("docker"):
        return [], []
    rc, out, err = run(["docker", "system", "df", "--format", "{{json .}}"], timeout=60)
    if rc != 0:
        if "permission denied" in err.lower():
            return [], ["Docker: Reclaim isn't allowed to talk to Docker, so Docker wasn't checked. "
                        "You can run 'sudo docker system df' to see what's reclaimable."]
        return [], ["Docker: not running, so it wasn't checked."]
    df = P.parse_docker_df(out)
    specs = [
        ("Build Cache", "docker:build-cache", "Docker build cache", S,
         "Intermediate layers from docker build.", "Rebuilt on the next docker build (slower first build).",
         ["docker", "builder", "prune", "-f"]),
        ("Containers", "docker:containers", "Stopped Docker containers", R,
         "Containers that have exited. Files written inside them are lost when removed.",
         "Start a new container from the same image.", ["docker", "container", "prune", "-f"]),
        ("Images", "docker:images", "Unused Docker images", R,
         "Images that no container uses.", "docker pull or docker build them again.",
         ["docker", "image", "prune", "-a", "-f"]),
    ]
    items = [Item(id=iid, category=CAT_CONTAINERS, title=title, size=df.get(t, 0), safety=safety,
                  location="/var/lib/docker",
                  preselect=safety is S, why=why, restore=restore, action=Action("command", argv=argv))
             for t, iid, title, safety, why, restore, argv in specs]
    return items, ["Docker volumes are never touched: they hold data."]


# ---- android ------------------------------------------------------------------

def scan_android(ctx):
    home = ctx.home
    avd_root = os.path.join(home, ".android", "avd")
    items = []
    for ini in sorted(glob.glob(os.path.join(avd_root, "*.ini"))):
        name = os.path.basename(ini)[:-4]
        avd = os.path.join(avd_root, name + ".avd")
        if not os.path.isdir(avd) or os.path.islink(avd):
            continue
        last = last_activity(avd)
        items.append(Item(
            id=f"avd:{name}", category=CAT_EMULATORS, title=f"Emulator {name.replace('_', ' ')}",
            size=disk_usage(avd), safety=R, preselect=days_since(last) >= ctx.avd_stale_days,
            where=f"{tilde(avd, home)} · last used {ago(last)}",
            why="An Android virtual device: its disk image, snapshots and settings.",
            restore="Create a new one in Android Studio's Device Manager. Apps and data inside it are lost.",
            action=Action("delete_paths", paths=[avd, ini]),
        ))
    return items, []


# ---- trash & thumbnails --------------------------------------------------------

def scan_personal(ctx):
    home = ctx.home
    items = []
    trash = os.path.join(home, ".local", "share", "Trash")
    parts = [os.path.join(trash, p) for p in ("files", "info", "expunged")]
    size = sum(disk_usage(p) for p in parts if os.path.isdir(p))
    if size:
        items.append(Item(
            id="trash", category=CAT_PERSONAL, title="Trash", size=size, safety=R,
            why="Files you deleted. They stay in the Trash until it's emptied.",
            restore="Can't be restored after emptying. Check the Trash first.",
            where=tilde(trash, home), action=Action("empty_dirs", paths=[p for p in parts if os.path.isdir(p)]),
        ))
    thumbs = os.path.join(home, ".cache", "thumbnails")
    if os.path.isdir(thumbs):
        items.append(Item(
            id="thumbnails", category=CAT_PERSONAL, title="Thumbnail cache", size=disk_usage(thumbs),
            safety=S, preselect=True,
            why="Preview images of your files, including files that no longer exist.",
            restore="The file manager recreates them as you browse.",
            where=tilde(thumbs, home), action=Action("empty_dirs", paths=[thumbs]),
        ))
    if not ctx.sandbox:
        items += _other_drive_trash(home)
    items += _old_installers(home, ctx.stale_days)
    items += _old_downloads(home)
    return items, []


def _other_drive_trash(home: str) -> list[Item]:
    """The Trash folders Files creates on other drives (<drive>/.Trash-<uid>)."""
    from ..storage import disks
    from ..userops import other_trash_dirs
    items = []
    mounted = {d["mount"]: d for d in disks(home) if not d["has_home"]}
    for t in other_trash_dirs(list(mounted)):
        d = mounted[os.path.dirname(t)]
        parts = [os.path.join(t, p) for p in ("files", "info", "expunged") if os.path.isdir(os.path.join(t, p))]
        size = sum(disk_usage(p) for p in parts)
        if parts and size:
            items.append(Item(
                id=f"trash:{d['mount']}", category=CAT_PERSONAL, title=f"Trash on {d['label']}", size=size, safety=R,
                why=f"Files you deleted from the drive {d['label']}. Each drive keeps its own Trash.",
                restore="Can't be restored after emptying. Check the Trash in Files first.",
                where=t, location=t, action=Action("other_trash", paths=parts),
            ))
    return items


INSTALLER_EXTS = (".deb", ".rpm", ".appimage", ".run", ".flatpakref", ".snap", ".exe", ".msi", ".dmg", ".pkg")


def _old_installers(home: str, stale_days: int) -> list[Item]:
    """Installer files sitting in Downloads. Sent to the Trash, not deleted."""
    dl = os.path.join(home, "Downloads")
    found = []
    try:
        entries = list(os.scandir(dl))
    except OSError:
        return []
    for e in entries:
        if e.is_file(follow_symlinks=False) and e.name.lower().endswith(INSTALLER_EXTS):
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            found.append((e.path, st.st_blocks * 512, max(st.st_mtime, st.st_atime)))
    if not found:
        return []
    found.sort(key=lambda f: -f[1])
    newest = max(f[2] for f in found)
    return [Item(
        id="installers", category=CAT_PERSONAL, title=f"Installers in Downloads ({len(found)})",
        size=sum(f[1] for f in found), safety=R, preselect=False,
        why="Setup files you downloaded (.deb, AppImage, .run, …). Once an app is installed the installer "
            "isn't needed. AppImages are apps themselves: keep the ones you still run.",
        restore="They go to the Trash, so you can restore them from Files until you empty it.",
        where=f"{tilde(dl, home)} · newest opened {ago(newest)}",
        contents=[os.path.basename(f[0]) for f in found], action=Action("trash_paths", paths=[f[0] for f in found]),
    )]


SCANNERS = [scan_caches, scan_projects, scan_docker, scan_android, scan_personal]


OLD_DOWNLOAD_DAYS = 90


def _old_downloads(home: str, days: int = OLD_DOWNLOAD_DAYS) -> list[Item]:
    """Files in Downloads not opened or changed for months (installers are listed separately).
    Review only; they go to the Trash."""
    dl = os.path.join(home, "Downloads")
    found = []
    try:
        entries = list(os.scandir(dl))
    except OSError:
        return []
    for e in entries:
        if not e.is_file(follow_symlinks=False) or e.name.startswith(".") or e.name.lower().endswith(INSTALLER_EXTS):
            continue
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if days_since(max(st.st_atime, st.st_mtime)) >= days:
            found.append((e.path, st.st_blocks * 512))
    if not found:
        return []
    found.sort(key=lambda f: -f[1])
    return [Item(
        id="old-downloads", category=CAT_PERSONAL, title=f"Old downloads ({len(found)})",
        size=sum(f[1] for f in found), safety=R, preselect=False,
        why=f"Files in Downloads you haven't opened or changed for {days}+ days. Usually things you needed once.",
        restore="They go to the Trash, so you can restore them from Files until you empty it.",
        where=f"{tilde(dl, home)} · not opened in {days // 30}+ months",
        contents=[os.path.basename(f[0]) for f in found], action=Action("trash_paths", paths=[f[0] for f in found]),
    )]
