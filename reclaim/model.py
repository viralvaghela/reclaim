"""Data model shared by scanners, the engine, the CLI and the GUI."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Safety(str, Enum):
    # Regenerated automatically, or never needed again. Pre-selected.
    SAFE = "safe"
    # Safe to delete, but you may want it, or getting it back costs time or bandwidth.
    REVIEW = "review"


# Category names, in display order.
CAT_APPS = "Old app versions"
CAT_PACKAGES = "Unused packages"
CAT_LOGS = "Logs & crash reports"
CAT_CACHES = "Developer caches"
CAT_PROJECTS = "Project build folders"
CAT_CONTAINERS = "Containers"
CAT_EMULATORS = "Android emulators"
CAT_PERSONAL = "Trash & thumbnails"
CAT_BROWSERS = "Browser & app caches"
CAT_PRIVACY = "Privacy"

# Short names for the command line (reclaim clean --category caches)
CATEGORY_KEYS = {"apps": CAT_APPS, "packages": CAT_PACKAGES, "logs": CAT_LOGS, "browsers": CAT_BROWSERS,
                 "caches": CAT_CACHES, "projects": CAT_PROJECTS, "containers": CAT_CONTAINERS,
                 "emulators": CAT_EMULATORS, "personal": CAT_PERSONAL, "privacy": CAT_PRIVACY}

CATEGORY_ORDER = [
    CAT_APPS, CAT_PACKAGES, CAT_LOGS, CAT_BROWSERS, CAT_CACHES,
    CAT_PROJECTS, CAT_CONTAINERS, CAT_EMULATORS, CAT_PERSONAL, CAT_PRIVACY,
]


@dataclass
class Action:
    """How to clean an item.

    kind:
      delete_paths  remove these files/folders (must live inside the home folder)
      empty_dirs    delete everything inside these folders, keep the folders
      command       run argv as the current user
      user_op       a whitelisted operation run as the current user (op), e.g.
                    clearing Firefox history while keeping bookmarks
      other_trash   empty a Trash folder on another drive (<mount>/.Trash-<uid>)
      root          a whitelisted operation run by the root helper (root_op)

    guard: {"app": "Firefox", "names": [...], "exe": [...]}: the app that must
    be closed before cleaning (matched against running process names / paths).
    """
    kind: str
    paths: list[str] = field(default_factory=list)
    argv: list[str] = field(default_factory=list)
    root_op: dict | None = None
    op: dict | None = None
    guard: dict | None = None


@dataclass
class Item:
    id: str
    category: str
    title: str
    size: int                 # bytes on disk we expect to free
    safety: Safety
    why: str                  # what it is and why it's safe to remove
    restore: str              # how to get it back if you need it
    action: Action
    where: str = ""           # short location / age line shown under the title
    contents: list[str] = field(default_factory=list)  # long list (packages, refs) for tooltips
    preselect: bool = False
    location: str = ""        # a path on the filesystem this item frees space on
    warning: str = ""         # shown when confirming (e.g. "signs you out of websites")
    always_show: bool = False  # list even when tiny (privacy items)
    blocked: str = ""         # why it can't be cleaned right now (e.g. "Firefox is open")

    @property
    def needs_root(self) -> bool:
        return self.action.kind == "root"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["safety"] = self.safety.value
        d["needs_root"] = self.needs_root
        return d


@dataclass
class Context:
    """What a scan needs to know: whose home, and the user's rules."""
    home: str
    stale_days: int = 30
    avd_stale_days: int = 90
    excludes: tuple[str, ...] = ()
    sandbox: bool = False

    def excluded(self, path: str) -> bool:
        return any(path == e or path.startswith(e.rstrip("/") + "/") for e in self.excludes)


@dataclass
class ScanResult:
    items: list[Item] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(i.size for i in self.items)
