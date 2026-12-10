"""Project identity for the package: the rule itself is in `dmem.identity` (shared with the agent hooks); this module
reads the bindings from the database and names a new decision's Context.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from dmem import base, registry
from dmem import identity as _identity
from dmem.identity import Place

__all__ = ["DEFAULT_BRANCHES", "Place", "locate", "project_of", "thread_name"]

DEFAULT_BRANCHES = ("main", "master")


def locate(cwd: Path) -> Place:
    """The workspace of the folder `cwd` (see `dmem.identity.locate`)."""
    return _identity.locate(cwd, base.home())


def project_of(conn: sqlite3.Connection, place: Place) -> str | None:
    """The id of the project bound to this workspace (a worktree falls back to its main checkout's), or None."""
    found = registry.by_path(conn, place.root)
    if found is None and place.kind == "worktree" and place.main:
        found = registry.by_path(conn, place.main)
    return found


def thread_name(place: Place | None, thread: str | None) -> str:
    """The Context a new decision goes into: the draft's thread, else a branch other than main or master, else
    `general`."""
    if thread:
        return thread
    if place is not None and place.branch and place.branch not in DEFAULT_BRANCHES:
        return place.branch
    return "general"
