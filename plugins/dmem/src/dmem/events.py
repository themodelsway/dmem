"""The append-only event log: the envelope, appending (and applying) one event, and replay.

An event is stored as one row of the `events` table, tagged with the project it belongs to; everything else in the
database is derived from these rows.
Every id an event creates is inside its data, so applying it never makes new ids or reads the clock.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from typing import Any, Final, TypedDict

from dmem import base, ids
from dmem.base import ToolError

VERSION: Final[int] = 1


class Event(TypedDict):
    """One stored event."""

    seq: int
    id: str
    v: int
    at: str
    type: str
    project: str
    subject: str | None
    data: dict[str, Any]


Applier = Callable[[sqlite3.Connection, Event], None]


def dump(value: Any) -> str:
    """Compact JSON for stored data (NaN and infinity refused)."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def append(conn: sqlite3.Connection, kind: str, project: str, subject: str | None, data: dict[str, Any],
           apply: Applier) -> Event:
    """Store a new event of `project` and apply it to the derived tables, inside the caller's open write
    transaction."""
    event_id, at = ids.new_id("E"), base.now_text()
    cursor = conn.execute("INSERT INTO events(id, v, at, type, project_id, subject, data) VALUES(?, ?, ?, ?, ?, ?, ?)",
                          (event_id, VERSION, at, kind, project, subject, dump(data)))
    event = Event(seq=int(cursor.lastrowid or 0), id=event_id, v=VERSION, at=at, type=kind, project=project,
                  subject=subject, data=data)
    apply(conn, event)
    return event


def _from_row(row: sqlite3.Row | tuple[Any, ...], where: str) -> Event:
    """An Event from a row (seq, id, v, at, type, project_id, subject, data).

    Raises:
        ToolError: the row was written by a newer version or its data is not valid JSON.
    """
    seq, event_id, version, at, kind, project, subject, data = tuple(row)
    if version != VERSION:
        raise ToolError(f"Event {seq} in {where} has format version {version}; this program knows version {VERSION}. "
                        "Update decision-memory; nothing was changed.")
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError as exc:
        raise ToolError(f"Event {seq} in {where} is not valid JSON; restore the file with `dmem restore`.") from exc
    return Event(seq=seq, id=event_id, v=version, at=at, type=kind, project=project, subject=subject, data=parsed)


COLUMNS: Final[str] = "seq, id, v, at, type, project_id, subject, data"


def read(conn: sqlite3.Connection, after_seq: int = 0, where: str = "the database",
         project: str | None = None) -> Iterator[Event]:
    """The events after `after_seq` (of one project, or of all), in the order they were stored."""
    if project is None:
        rows = conn.execute(f"SELECT {COLUMNS} FROM events WHERE seq > ? ORDER BY seq", (after_seq,))
    else:
        rows = conn.execute(f"SELECT {COLUMNS} FROM events WHERE seq > ? AND project_id = ? ORDER BY seq",
                            (after_seq, project))
    for row in rows:
        yield _from_row(row, where)


def last(conn: sqlite3.Connection) -> tuple[int, str] | None:
    """(seq, id) of the newest event, or None for an empty log."""
    row = conn.execute("SELECT seq, id FROM events ORDER BY seq DESC LIMIT 1").fetchone()
    return (int(row[0]), str(row[1])) if row else None


def insert(conn: sqlite3.Connection, event: Event) -> None:
    """Store an event as it is, keeping its seq, id and time (prune, restore and the move from the earlier layout;
    inside the caller's transaction)."""
    conn.execute(f"INSERT INTO events({COLUMNS}) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                 (event["seq"], event["id"], event["v"], event["at"], event["type"], event["project"],
                  event["subject"], dump(event["data"])))


def replay(conn: sqlite3.Connection, apply: Applier, where: str = "the database", project: str | None = None,
           only: frozenset[str] | None = None) -> int:
    """Apply every stored event (of one project, and of the types in `only`, when given) in order, inside the
    caller's transaction; return how many."""
    count = 0
    for event in list(read(conn, 0, where, project)):
        if only is None or event["type"] in only:
            apply(conn, event)
            count += 1
    return count
