"""The registry store: project identities, the folders each project was seen in, and sharing settings.

It holds no decision content. Changes are events (`project.seen`, `project.path`, `project.updated`).
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any, Final

from dmem.events import Event, dump

SHARING: Final[tuple[str, ...]] = ("tech", "none")


def apply(conn: sqlite3.Connection, event: Event) -> None:
    """Apply one registry event to the derived tables.

    Raises:
        ValueError: the event type is unknown to this version.
    """
    handler = HANDLERS.get(event["type"])
    if handler is None:
        raise ValueError(f"unknown event type {event['type']!r} in the registry")
    handler(conn, event)


def _seen(conn: sqlite3.Connection, event: Event) -> None:
    d = event["data"]
    conn.execute("""INSERT INTO projects(id, name, roots, remote, strength, sharing, first_seen)
        VALUES(?, ?, ?, ?, ?, 'tech', ?)""", (d["id"], d["name"], dump(d["roots"]), d.get("remote"), d["strength"], event["at"]))
    _path(conn, d["id"], d["path"], event)


def _path(conn: sqlite3.Connection, project_id: str, path: str, event: Event) -> None:
    """Record that a project was seen at a folder; the event's number orders sightings within the same second."""
    at = event["at"]
    conn.execute("""INSERT INTO paths(project_id, path, first_seen, last_seen, last_seq) VALUES(?, ?, ?, ?, ?)
        ON CONFLICT(project_id, path) DO UPDATE SET last_seen = excluded.last_seen, last_seq = excluded.last_seq""",
                 (project_id, path, at, at, event["seq"]))


def _path_event(conn: sqlite3.Connection, event: Event) -> None:
    _path(conn, event["data"]["id"], event["data"]["path"], event)


def _updated(conn: sqlite3.Connection, event: Event) -> None:
    d = event["data"]
    if d["field"] not in ("sharing", "remote", "name"):
        raise ValueError(f"project field {d['field']!r} cannot be updated")
    conn.execute(f"UPDATE projects SET {d['field']} = ? WHERE id = ?", (d["value"], d["id"]))


HANDLERS: Final[dict[str, Callable[[sqlite3.Connection, Event], None]]] = {
    "project.seen": _seen, "project.path": _path_event, "project.updated": _updated,
}


# ---------------------------------------------------------------- reading

def _project(row: sqlite3.Row) -> dict[str, Any]:
    out = {k: row[k] for k in row.keys()}
    out["roots"] = json.loads(out["roots"])
    return out


def projects(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every known project, oldest first."""
    return [_project(r) for r in conn.execute("SELECT * FROM projects ORDER BY first_seen, id")]


def project(conn: sqlite3.Connection, project_id: str) -> dict[str, Any] | None:
    """One project, or None."""
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _project(row) if row else None


def paths(conn: sqlite3.Connection, project_id: str) -> list[dict[str, Any]]:
    """The folders a project was seen in, most recently seen first; the first one is current."""
    rows = conn.execute("SELECT path, first_seen, last_seen FROM paths WHERE project_id = ? ORDER BY last_seen DESC, last_seq DESC, path",
                        (project_id,)).fetchall()
    return [{"path": r[0], "first_seen": r[1], "last_seen": r[2], "current": n == 0} for n, r in enumerate(rows)]


def by_path(conn: sqlite3.Connection, path: str) -> str | None:
    """The id of the project last seen at exactly this folder, or None."""
    row = conn.execute("SELECT project_id FROM paths WHERE path = ? ORDER BY last_seen DESC, last_seq DESC LIMIT 1", (path,)).fetchone()
    return row[0] if row else None
