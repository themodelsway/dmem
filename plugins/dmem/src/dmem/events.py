"""The append-only event log inside a store: the envelope, appending (and applying) one event, and replay.

An event is stored as one row of the `events` table; everything else in the store is derived from these rows.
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
    subject: str | None
    data: dict[str, Any]


Applier = Callable[[sqlite3.Connection, Event], None]


def dump(value: Any) -> str:
    """Compact JSON for stored data (NaN and infinity refused)."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def append(conn: sqlite3.Connection, kind: str, subject: str | None, data: dict[str, Any], apply: Applier) -> Event:
    """Store a new event and apply it to the derived tables, inside the caller's open write transaction."""
    event_id, at = ids.new_id("E"), base.now_text()
    cursor = conn.execute("INSERT INTO events(id, v, at, type, subject, data) VALUES(?, ?, ?, ?, ?, ?)",
                          (event_id, VERSION, at, kind, subject, dump(data)))
    event = Event(seq=int(cursor.lastrowid or 0), id=event_id, v=VERSION, at=at, type=kind, subject=subject, data=data)
    apply(conn, event)
    return event


def _from_row(row: sqlite3.Row | tuple[Any, ...], where: str) -> Event:
    """An Event from a row (seq, id, v, at, type, subject, data).

    Raises:
        ToolError: the row was written by a newer version or its data is not valid JSON.
    """
    seq, event_id, version, at, kind, subject, data = tuple(row)
    if version != VERSION:
        raise ToolError(f"Event {seq} in {where} has format version {version}; this program knows version {VERSION}. "
                        "Update decision-memory; nothing was changed.")
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError as exc:
        raise ToolError(f"Event {seq} in {where} is not valid JSON; restore the store with `dmem restore`.") from exc
    return Event(seq=seq, id=event_id, v=version, at=at, type=kind, subject=subject, data=parsed)


def read(conn: sqlite3.Connection, after_seq: int = 0, where: str = "the store") -> Iterator[Event]:
    """The events after `after_seq`, in the order they were stored."""
    rows = conn.execute("SELECT seq, id, v, at, type, subject, data FROM events WHERE seq > ? ORDER BY seq",
                        (after_seq,))
    for row in rows:
        yield _from_row(row, where)


def seq_of(conn: sqlite3.Connection, event_id: str) -> int:
    """The position of an event id in this store's log (0 when unknown)."""
    row = conn.execute("SELECT seq FROM events WHERE id = ?", (event_id,)).fetchone()
    return int(row[0]) if row else 0


def last(conn: sqlite3.Connection) -> tuple[int, str] | None:
    """(seq, id) of the newest event, or None for an empty log."""
    row = conn.execute("SELECT seq, id FROM events ORDER BY seq DESC LIMIT 1").fetchone()
    return (int(row[0]), str(row[1])) if row else None


def replay(conn: sqlite3.Connection, apply: Applier, where: str = "the store") -> int:
    """Apply every stored event in order (inside the caller's transaction); return how many."""
    count = 0
    for event in list(read(conn, 0, where)):
        apply(conn, event)
        count += 1
    return count
