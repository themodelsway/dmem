"""The registry part of the database: the projects, and which folder is bound to which project.

It holds no decision content. Changes are events (`project.created`, `folder.bound`, `folder.unbound`, `project.updated`). A folder is
bound to one project at a time, by its real path; only `dmem init`, `dmem project link` and the browser bind one.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any, Final

from dmem.events import Event

SHARING: Final[tuple[str, ...]] = ("tech", "none")
UPDATABLE: Final[tuple[str, ...]] = ("sharing", "name")


def _created(conn: sqlite3.Connection, event: Event) -> None:
    conn.execute("INSERT OR IGNORE INTO projects(id, name, sharing, first_seen) VALUES(?, ?, 'tech', ?)",
                 (event["project"], event["data"]["name"], event["at"]))


def _bound(conn: sqlite3.Connection, event: Event) -> None:
    """Bind a folder to the event's project (a folder bound before to another project moves over)."""
    conn.execute("""INSERT INTO folders(path, project_id, bound_at, seq) VALUES(?, ?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET project_id = excluded.project_id, bound_at = excluded.bound_at,
        seq = excluded.seq""", (event["data"]["path"], event["project"], event["at"], event["seq"]))


def _unbound(conn: sqlite3.Connection, event: Event) -> None:
    """Release a folder that is gone (a moved folder's old path), when it is still bound to the event's project."""
    conn.execute("DELETE FROM folders WHERE path = ? AND project_id = ?", (event["data"]["path"], event["project"]))


def _updated(conn: sqlite3.Connection, event: Event) -> None:
    d = event["data"]
    if d["field"] not in UPDATABLE:
        raise ValueError(f"project field {d['field']!r} cannot be updated")
    conn.execute(f"UPDATE projects SET {d['field']} = ? WHERE id = ?", (d["value"], event["project"]))


HANDLERS: Final[dict[str, Callable[[sqlite3.Connection, Event], None]]] = {
    "project.created": _created, "folder.bound": _bound, "folder.unbound": _unbound,
    "project.updated": _updated,
}


# ---------------------------------------------------------------- reading

def _project(row: sqlite3.Row) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


def projects(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every project, oldest first (the browser and whole-file maintenance only)."""
    return [_project(r) for r in conn.execute("SELECT * FROM projects ORDER BY first_seen, id")]


def project(conn: sqlite3.Connection, project_id: str) -> dict[str, Any] | None:
    """One project, or None."""
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _project(row) if row else None


def folders(conn: sqlite3.Connection, project_id: str) -> list[dict[str, Any]]:
    """The folders bound to a project, most recently bound first; the first one is current."""
    rows = conn.execute("SELECT path, bound_at FROM folders WHERE project_id = ? ORDER BY seq DESC",
                        (project_id,)).fetchall()
    return [{"path": r[0], "bound_at": r[1], "current": n == 0} for n, r in enumerate(rows)]


def by_path(conn: sqlite3.Connection, path: str) -> str | None:
    """The id of the project bound to exactly this folder, or None."""
    row = conn.execute("SELECT project_id FROM folders WHERE path = ?", (path,)).fetchone()
    return row[0] if row else None


def bindings(conn: sqlite3.Connection) -> dict[str, str]:
    """{folder: project id} for every bound folder (for the hooks' cache)."""
    return {r[0]: r[1] for r in conn.execute("SELECT path, project_id FROM folders")}
