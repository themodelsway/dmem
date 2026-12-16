"""Which workspace a folder is in, and what kind it is: the one rule for every command and for the agent hooks.

dmem tells a project by its local folder only (project-identity spec). It never runs git and never reads a remote:

  workspace  inside a git checkout, the nearest folder at or above the current one that holds `.dmem/config.toml`,
             never above the checkout's top folder (the first folder holding `.git`, looked for up to the home
             folder), else that top folder; outside git, the current folder itself (no folder above it is used,
             as Codex does with its project root)
  kind       `git` (a `.git` folder, a submodule, or a `.git` file that does not prove a worktree), `worktree` (a
             `.git` file naming a linked worktree's git folder that names this folder back), `bare-worktree` (such
             a worktree of a bare repository) or `folder` (no git)
  project    the project bound to the workspace folder in the database, counted only while the session can read
             the workspace's `.dmem/config.toml` (so a replaced folder, or one the sandbox blocks, shows nothing);
             for a worktree without its own, its main checkout's, under the same rule. A worktree is never a
             separate project.
  settings   the workspace's own `.dmem/config.toml`; for a worktree without its own, its main checkout's

This module uses only the standard library, imports nothing from `dmem` and runs on Python 3.9, because the hook
script loads it by its file path (the hook has no environment of its own). `projects` re-exports it for the package.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

FOLDER = ".dmem"
FILE = "config.toml"
READABLE, MISSING, DENIED = "readable", "missing", "denied"


@dataclass
class Place:
    """What a working folder says about its workspace."""

    root: str                       # the workspace folder, as a real path
    kind: str                       # git, worktree, bare-worktree or folder
    set_up: bool = False            # the workspace's .dmem/config.toml exists and this process can read it
    main: str | None = None         # a worktree's main checkout folder, when its git folder names it
    branch: str | None = None       # the checked-out branch, read from HEAD (None when detached or not git)
    common: str | None = None       # a worktree's shared git folder (finds a main checkout with an outside git folder)


def _real(path: str | Path) -> str:
    return os.path.realpath(str(path))


def _read(path: str | Path) -> str | None:
    """A small text file's content, stripped, or None when it cannot be read."""
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


def settings_state(folder: str | Path) -> str:
    """READABLE when `folder/.dmem/config.toml` can be opened by this process (a sandbox or privacy denial shows
    only on a real open), MISSING when there is no such file, else DENIED."""
    path = Path(folder) / FOLDER / FILE
    try:
        os.close(os.open(str(path), os.O_RDONLY))
    except FileNotFoundError:
        return MISSING
    except OSError:
        return DENIED
    return READABLE if path.is_file() else MISSING


def is_workspace(folder: Path, data_home: Path) -> bool:
    """True when `folder` holds a workspace's settings that this process can read (and its `.dmem` is not the data
    home itself)."""
    return _real(folder / FOLDER) != _real(data_home) and settings_state(folder) == READABLE


def pointer(folder: str | Path) -> str | None:
    """The git folder a `.git` file in `folder` names (`gitdir: PATH`), as a real path; None for anything else."""
    text = _read(Path(folder) / ".git")
    if text is None or not text.startswith("gitdir:"):
        return None
    return _real(Path(folder) / text[len("gitdir:"):].strip())


def _git_dir(root: Path) -> tuple[str, str | None, str | None]:
    """(kind, the git folder, a worktree's shared git folder) for a folder holding `.git`.

    A `.git` file proves a linked worktree only when the git folder it names has a `commondir` and its `gitdir`
    names this folder's `.git` back; a copied `.git` file proves nothing, so that folder counts as its own checkout.
    """
    if (root / ".git").is_dir():
        return "git", str(root / ".git"), None
    target = pointer(root)
    if target is None:
        return "git", None, None
    common, back = _read(Path(target) / "commondir"), _read(Path(target) / "gitdir")
    if common is None or back is None or _real(Path(target) / back) != _real(root / ".git"):
        return "git", target, None                  # a submodule, an outside git folder, or a copied pointer
    shared = _real(Path(target) / common)
    config = _read(Path(shared) / "config") or ""
    bare = re.search(r"(?im)^\s*bare\s*=\s*true\s*$", config) is not None
    return ("bare-worktree" if bare else "worktree"), target, shared


def _place(root: Path, data_home: Path) -> Place:
    """The Place of a workspace folder."""
    set_up = is_workspace(root, data_home)
    if not os.path.lexists(str(root / ".git")):
        return Place(root=_real(root), kind="folder", set_up=set_up)
    kind, git_dir, common = _git_dir(root)
    main = os.path.dirname(common) if kind == "worktree" and common and os.path.basename(common) == ".git" else None
    branch = None
    head = _read(Path(git_dir) / "HEAD") if git_dir else None
    if head and head.startswith("ref: refs/heads/"):
        branch = head[len("ref: refs/heads/"):]
    return Place(root=_real(root), kind=kind, set_up=set_up, main=main, branch=branch, common=common)


def locate(cwd: Path, data_home: Path) -> Place:
    """The workspace of the folder `cwd`: inside a git checkout, the nearest folder holding `.dmem/config.toml`,
    never above the checkout's top folder, else that top folder; outside git (no `.git` up to the home folder),
    `cwd` itself."""
    start = Path(_real(cwd))
    home = Path(_real(Path.home()))
    nearest: Path | None = None                  # the nearest set-up folder seen, used only inside a checkout
    current = start
    while True:
        if nearest is None and is_workspace(current, data_home):
            nearest = current
        if os.path.lexists(str(current / ".git")):
            return _place(nearest or current, data_home)
        if current in (home, current.parent):
            return _place(start, data_home)
        current = current.parent


def main_checkout(place: Place, bound: Mapping[str, str]) -> str | None:
    """A worktree's main checkout: the folder its shared git folder sits in, else (a main checkout whose git folder
    is elsewhere) the bound folder whose `.git` file names that shared git folder."""
    if place.kind != "worktree":
        return None
    if place.main:
        return place.main
    return next((folder for folder in bound if place.common and pointer(folder) == place.common), None)


def settings_folder(place: Place, bound: Mapping[str, str], data_home: Path) -> str | None:
    """The folder whose `.dmem/config.toml` the workspace uses: its own while readable; for a worktree without
    that, its main checkout's while readable; else None."""
    if place.set_up:
        return place.root
    main = main_checkout(place, bound)
    return main if main and is_workspace(Path(main), data_home) else None


def lookup(place: Place, bound: Mapping[str, str], data_home: Path) -> str | None:
    """The project id of the workspace: its own binding while its settings can be read; for a worktree without
    that, its main checkout's binding while the main checkout's settings can be read. `bound` maps folders to
    project ids (the database's bindings, or the hooks' cache of them)."""
    if place.set_up and place.root in bound:
        return bound[place.root]
    main = main_checkout(place, bound)
    if main and main in bound and is_workspace(Path(main), data_home):
        return bound[main]
    return None
