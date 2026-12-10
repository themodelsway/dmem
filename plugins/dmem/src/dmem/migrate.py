"""The one-time move from the earlier layout (a registry, a commons and one store per project) into the one database
file. `dmem init` runs it when it finds the earlier registry and no database yet.

Every event keeps its id and time and gets its project: the registry's `project.seen` becomes `project.created` and
a `folder.bound` for its folder, `project.path` becomes `folder.bound` (the folder last seen wins, as before),
`project.updated` keeps its name and sharing changes (remotes are no longer used). Each project store's events
follow, with its harvest progress. The old files are moved, never deleted, into a backup folder.
"""
from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from dmem import base, stores

OLD_FILES = ("registry.sqlite", "commons", "projects")


def _rows(path: Path, sql: str) -> list[tuple[Any, ...]]:
    """Rows of a query on an old store, read only."""
    with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        return [tuple(r) for r in conn.execute(sql)]


def _registry_events(path: Path) -> list[tuple[str, str, str, str, dict[str, Any]]]:
    """(id, at, type, project, data) of the new registry events, in order."""
    out = []
    for event_id, at, kind, raw in _rows(path, "SELECT id, at, type, data FROM events ORDER BY seq"):
        data = json.loads(raw)
        pid = data["id"]
        if kind == "project.seen":
            out.append((event_id, at, "project.created", pid, {"name": data["name"]}))
            out.append((event_id + "-F", at, "folder.bound", pid, {"path": data["path"]}))
        elif kind == "project.path":
            out.append((event_id, at, "folder.bound", pid, {"path": data["path"]}))
        elif kind == "project.updated" and data["field"] in ("name", "sharing"):
            out.append((event_id, at, kind, pid, {"field": data["field"], "value": data["value"]}))
    return out


def _add(conn: sqlite3.Connection, event_id: str, at: str, kind: str, project: str, subject: str | None,
         data: dict[str, Any]) -> None:
    conn.execute("INSERT INTO events(id, v, at, type, project_id, subject, data) VALUES(?, 1, ?, ?, ?, ?, ?)",
                 (event_id, at, kind, project, subject, json.dumps(data, ensure_ascii=False, separators=(",", ":"))))


def _project_events(conn: sqlite3.Connection, project_id: str, store: Path) -> None:
    """Copy one old project store's events and harvest progress (inside the caller's transaction)."""
    for event_id, at, kind, subject, raw in _rows(store, "SELECT id, at, type, subject, data FROM events ORDER BY seq"):
        _add(conn, event_id, at, kind, project_id, subject, json.loads(raw))
    for key, value in _rows(store, "SELECT key, value FROM meta WHERE key = 'harvest'"):
        conn.execute("INSERT INTO project_meta(project_id, key, value) VALUES(?, ?, ?)", (project_id, key, value))


def move_legacy() -> int:
    """Move the earlier layout's data into a new database file; return how many projects it holds."""
    home = base.home()
    registry_events = _registry_events(base.legacy_registry_path())
    known = {e[3] for e in registry_events}
    project_stores = sorted(p for p in (home / "projects").glob("*/store.sqlite") if p.parent.name in known)
    store = stores.open_store(base.db_path(), create=True)
    try:
        with store.transaction(write=True) as conn:
            for event_id, at, kind, pid, data in registry_events:
                _add(conn, event_id, at, kind, pid, None, data)
            for path in project_stores:
                _project_events(conn, path.parent.name, path)
            stores.rebuild_derived(store)
    except BaseException:
        store.close()
        base.db_path().unlink(missing_ok=True)
        raise
    store.close()
    _set_aside(home)
    return len(known)


def _set_aside(home: Path) -> None:
    """Move the old files into a backup folder (never deleted)."""
    folder = base.backups_dir() / (base.now().strftime("%Y%m%dT%H%M%SZ") + "-earlier-layout")
    folder.mkdir(parents=True, exist_ok=True)
    for name in OLD_FILES:
        for suffix in ("", "-wal", "-shm"):
            path = home / (name + suffix)
            if path.exists():
                shutil.move(str(path), str(folder / path.name))
