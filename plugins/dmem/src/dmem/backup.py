"""Backup and restore of the one database file, using SQLite's online backup so copies are consistent while sessions
write.

  backups/<UTC timestamp>/dmem.sqlite

A backup and a full restore are whole-file maintenance: they never print decision content. Restore always takes a
safety backup first and copies into the live file page by page (other sessions simply wait); if the copy fails, the
safety backup is copied back. Restoring one project replaces only that project's decision events with the
backup's, in one transaction, and rebuilds its decision rows; every other project, and every folder binding, stays
as it is. Only the newest `backups_keep` folders are kept.
"""
from __future__ import annotations

import contextlib
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any, Final

from dmem import base, caches, config, events, ledger, operations, schema, stores
from dmem.base import ToolError, hide_home

FILE: Final[str] = "dmem.sqlite"
REQUIRED_TABLES: Final[tuple[str, ...]] = ("events", "projects", "folders", "decisions")
BUSY_CODES: Final[frozenset[int]] = frozenset({sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED})


class BusyTooLong(sqlite3.OperationalError):
    """A copy waited the busy timeout for another session's lock and gave up."""


def copy_database(source: sqlite3.Connection, target: sqlite3.Connection) -> None:
    """`source.backup(target)`, giving up after the busy timeout (Python's backup would otherwise retry forever).

    Raises:
        BusyTooLong: another session held a lock for longer than that.
    """
    deadline = time.monotonic() + stores.BUSY_TIMEOUT_MS / 1000

    def progress(status: int, _remaining: int, _total: int) -> None:
        if status in BUSY_CODES and time.monotonic() > deadline:
            raise BusyTooLong("database is locked")

    source.backup(target, progress=progress, sleep=0.05)


def _stamp() -> str:
    return base.now().strftime("%Y%m%dT%H%M%SZ")


def _new_folder(label: str = "") -> Path:
    """A new, empty, dated backup folder that no earlier backup has."""
    root = base.backups_dir()
    root.mkdir(parents=True, exist_ok=True)
    name = _stamp() + (f"-{label}" if label else "")
    for number in range(1, 1000):
        folder = root / (name if number == 1 else f"{name}-{number}")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder
    raise ToolError("Too many backups with the same time; try again in a second.")


def backup(label: str = "") -> dict[str, Any]:
    """Copy the database into a new dated folder; return {folder, files, path}. Older folders beyond the limit go.

    Raises:
        ToolError: the database was busy for too long or could not be copied (the partial folder is removed).
    """
    operations.require_init()
    folder = _new_folder(label)
    try:
        _copy(base.db_path(), folder / FILE)
    except (OSError, sqlite3.Error) as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise ToolError(f"Backup failed ({exc}); nothing was kept.") from exc
    prune(config.load()["backups_keep"])
    return {"folder": hide_home(str(folder)), "files": [FILE], "path": folder}


def _copy(source_file: Path, target_file: Path) -> None:
    """Copy one database file onto another (created when missing), page by page."""
    target_file.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(source_file, timeout=stores.BUSY_TIMEOUT_MS / 1000)) as source, \
            contextlib.closing(sqlite3.connect(target_file, timeout=stores.BUSY_TIMEOUT_MS / 1000)) as target:
        copy_database(source, target)


def prune(keep: int) -> list[str]:
    """Remove all but the newest `keep` backup folders; return the removed names."""
    root = base.backups_dir()
    folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name) if root.is_dir() else []
    removed = folders[:-keep] if keep and len(folders) > keep else []
    for folder in removed:
        shutil.rmtree(folder, ignore_errors=True)
    return [f.name for f in removed]


def backup_file(folder: Path) -> Path:
    """The checked database file of a backup folder.

    Raises:
        ToolError: the folder or its file is missing, damaged, or not a dmem database; nothing is changed then.
    """
    path = folder / FILE
    shown = hide_home(str(path))
    if not path.is_file():
        raise ToolError(f"No backup at {shown}; nothing was changed.")
    try:
        with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
            result = conn.execute("PRAGMA quick_check").fetchone()[0]
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            version = stores.version_of(conn)
    except sqlite3.DatabaseError as exc:
        result, tables, version = str(exc), set(), 0
    if result != "ok":
        raise ToolError(f"{shown} is damaged ({result}); nothing was changed.")
    if not set(REQUIRED_TABLES) <= tables:
        raise ToolError(f"{shown} is not a dmem database; nothing was changed.")
    if version > schema.VERSION:
        raise ToolError(f"{shown} was written by a newer version of decision-memory; nothing was changed.")
    return path


def restore(folder: Path) -> dict[str, Any]:
    """Restore the whole database from a backup folder; a safety backup is taken first.

    Raises:
        ToolError: the backup is missing or damaged (nothing is changed), or the copy failed (the safety backup was
            then put back).
    """
    operations.require_init()
    source = backup_file(folder)
    safety = backup("before-restore")
    try:
        _copy(source, base.db_path())
    except (OSError, sqlite3.Error) as exc:
        _copy(safety["path"] / FILE, base.db_path())
        raise ToolError(f"Restore failed ({exc}); the database was put back from {safety['folder']}.") from exc
    with stores.opened():
        pass                                           # brings an older backup's schema up to date
    caches.clear()
    return {"restored": [FILE], "safety_backup": safety["folder"]}


def restore_project(folder: Path, project: dict[str, Any]) -> dict[str, Any]:
    """Replace one project's decision events (and its harvest progress) with the backup's, in one transaction, and
    rebuild its decision rows; a safety backup is taken first. Folder bindings and other projects are untouched.

    Raises:
        ToolError: the backup is missing or damaged, or holds nothing of this project; nothing is changed then.
    """
    operations.require_init()
    source = backup_file(folder)
    with contextlib.closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as conn:
        old = [e for e in events.read(conn, project=project["id"], where=hide_home(str(source)))
               if e["type"] in ledger.TYPES]
        state = conn.execute("SELECT key, value FROM project_meta WHERE project_id = ?", (project["id"],)).fetchall()
    if not old:
        raise ToolError(f"The backup has no decisions of project {project['name']}; nothing was changed.")
    safety = backup("before-restore")
    with stores.opened() as store, store.transaction(write=True) as live:
        schema.lift_append_only(live)
        for event in [e for e in events.read(live, project=project["id"]) if e["type"] in ledger.TYPES]:
            live.execute("DELETE FROM events WHERE seq = ?", (event["seq"],))
        for event in old:
            events.insert(live, event)
        schema.create_events(live)
        live.execute("DELETE FROM project_meta WHERE project_id = ?", (project["id"],))
        live.executemany("INSERT INTO project_meta(project_id, key, value) VALUES(?, ?, ?)",
                         [(project["id"], k, v) for k, v in state])
        count = ledger.replay(live, project["id"])
    caches.clear()
    return {"restored": [project["name"]], "events": count, "safety_backup": safety["folder"]}
