"""Which workspace a folder is in, and what kind it is: the one rule for every command and for the agent hooks.

dmem tells a project by its local folder only (project-identity spec). It never runs git and never reads a remote:

  workspace  the nearest folder at or above the current one that holds `.dmem/config.toml`, without going above a
             git checkout's top folder or the home folder; when none is found, the checkout's top folder, else the
             folder itself
  kind       `git` (a `.git` folder, or a submodule's `.git` file), `worktree` (a `.git` file pointing into another
             checkout's `.git/worktrees/`), `bare-worktree` (a worktree of a bare repository) or `folder` (no git)
  project    the project bound to the workspace folder in the database; for a worktree without its own binding,
             the project of its main checkout. A worktree is never a separate project.

This module uses only the standard library, imports nothing from `dmem` and runs on Python 3.9, because the hook
script loads it by its file path (the hook has no environment of its own). `projects` re-exports it for the package.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Mapping

FOLDER = ".dmem"
FILE = "config.toml"
WORKTREES = "/.git/worktrees/"


@dataclass
class Place:
    """What a working folder says about its workspace."""

    root: str                       # the workspace folder, as a real path
    kind: str                       # git, worktree, bare-worktree or folder
    set_up: bool = False            # the workspace folder holds .dmem/config.toml
    main: str | None = None      # a worktree's main checkout folder
    branch: str | None = None    # the checked-out branch, read from HEAD (None when detached or not git)


def _real(path: str | Path) -> str:
    return os.path.realpath(str(path))


def is_workspace(folder: Path, data_home: Path) -> bool:
    """True when `folder` holds a workspace's settings (and its `.dmem` is not the data home itself)."""
    marker = folder / FOLDER
    return (marker / FILE).is_file() and _real(marker) != _real(data_home)


def _git_dir(root: Path) -> tuple[str, str | None]:
    """(kind, the git folder) for a folder holding `.git`: a folder, or a file naming where the git folder is."""
    dot_git = root / ".git"
    if dot_git.is_dir():
        return "git", str(dot_git)
    try:
        text = dot_git.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return "git", None
    if not text.startswith("gitdir:"):
        return "git", None
    target = _real(root / text[len("gitdir:"):].strip()).replace(os.sep, "/")
    if WORKTREES in target + "/":
        return "worktree", target
    if "/worktrees/" in target:
        return "bare-worktree", target
    return "git", target                            # a submodule: its own checkout


def _branch(git_dir: str | None) -> str | None:
    """The branch HEAD names (`ref: refs/heads/NAME`), or None."""
    if git_dir is None:
        return None
    try:
        head = (Path(git_dir) / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    prefix = "ref: refs/heads/"
    return head[len(prefix):] if head.startswith(prefix) else None


def _place(root: Path, data_home: Path) -> Place:
    """The Place of a workspace folder."""
    set_up = is_workspace(root, data_home)
    if not os.path.lexists(str(root / ".git")):
        return Place(root=_real(root), kind="folder", set_up=set_up)
    kind, git_dir = _git_dir(root)
    main = None
    if kind == "worktree" and git_dir:
        main = git_dir[:(git_dir + "/").index(WORKTREES)].replace("/", os.sep) or os.sep
    return Place(root=_real(root), kind=kind, set_up=set_up, main=main, branch=_branch(git_dir))


def locate(cwd: Path, data_home: Path) -> Place:
    """The workspace of the folder `cwd`: the nearest folder holding `.dmem/config.toml`, never above a git
    checkout's top folder nor the home folder; else the checkout's top folder, else `cwd` itself."""
    start = Path(_real(cwd))
    home = Path(_real(Path.home()))
    current = start
    while True:
        if is_workspace(current, data_home) or os.path.lexists(str(current / ".git")):
            return _place(current, data_home)
        if current in (home, current.parent):
            return _place(start, data_home)
        current = current.parent


def lookup(place: Place, bound: Mapping[str, str]) -> str | None:
    """The project id bound to the workspace folder; for a worktree without its own binding, its main checkout's.
    `bound` maps folders to project ids (the hooks' cache of the database's bindings)."""
    found = bound.get(place.root)
    if found is None and place.kind == "worktree" and place.main:
        found = bound.get(place.main)
    return found
