"""Project identity for the package: the rule itself is in `dmem.identity` (shared with the agent hooks); this module
reads the bindings from the database and names a new decision's Context.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from dmem import base, registry
from dmem import identity as _identity
from dmem.identity import READABLE, Place, settings_state

__all__ = ["DEFAULT_BRANCHES", "READABLE", "Place", "locate", "main_checkout", "project_of", "settings_folder",
           "settings_state", "thread_name"]

DEFAULT_BRANCHES = ("main", "master")


def locate(cwd: Path) -> Place:
    """The workspace of the folder `cwd` (see `dmem.identity.locate`)."""
    return _identity.locate(cwd, base.home())


def project_of(conn: sqlite3.Connection, place: Place) -> str | None:
    """The id of the project of this workspace (see `dmem.identity.lookup`: only while its settings can be read; a
    worktree falls back to its main checkout's), or None."""
    return _identity.lookup(place, registry.bindings(conn), base.home())


def settings_folder(conn: sqlite3.Connection, place: Place) -> str | None:
    """The folder whose settings this workspace uses (see `dmem.identity.settings_folder`), or None."""
    return _identity.settings_folder(place, registry.bindings(conn), base.home())


def main_checkout(conn: sqlite3.Connection, place: Place) -> str | None:
    """A worktree's main checkout folder, when dmem can tell it (see `dmem.identity.main_checkout`)."""
    return _identity.main_checkout(place, registry.bindings(conn))


def thread_name(place: Place | None, thread: str | None) -> str:
    """The Context a new decision goes into: the draft's thread, else a branch other than main or master, else
    `general`."""
    if thread:
        return thread
    if place is not None and place.branch and place.branch not in DEFAULT_BRANCHES:
        return place.branch
    return "general"
