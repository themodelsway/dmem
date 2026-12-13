"""Opening the one database file: durability settings, transactions, error handling and schema upkeep.

Every project lives in this one file; which project's decisions a command may read is decided by the scoping layer
(`dmem.ledger.Scope`), never by which file is opened. Standard library only.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from dmem import base, events, ledger, registry, schema
from dmem.base import ToolError, hide_home

BUSY_TIMEOUT_MS: Final[int] = 5000


class StoreError(ToolError):
    """The database could not be used (busy, damaged, missing or too new); nothing was changed."""

    troubleshoot = True


class StoreBusy(StoreError):
    """Another session held the database for longer than the busy timeout."""


class StoreDamaged(StoreError):
    """The file is not a readable dmem database."""


class NewerStore(StoreError):
    """The database was written by a newer version of the program."""


def _shown(path: Path) -> str:
    return hide_home(str(path))


@dataclass
class Store:
    """The open database file."""

    path: Path
    conn: sqlite3.Connection
    _depth: int = field(default=0, repr=False)

    @contextlib.contextmanager
    def transaction(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        """One transaction: commit at the end of the block, roll back when it raises; nested uses join the outer.

        Raises:
            StoreBusy: another session held the write lock for longer than the timeout.
            StoreDamaged: the file turned out not to be a readable store.
            ToolError: a constraint refused the change (nothing was changed).
        """
        if self._depth:
            self._depth += 1
            try:
                yield self.conn
            finally:
                self._depth -= 1
            return
        with self.errors():
            self.conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        self._depth = 1
        try:
            with self.errors():
                yield self.conn
                self.conn.execute("COMMIT")
        except BaseException:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise
        finally:
            self._depth = 0

    @contextlib.contextmanager
    def errors(self) -> Iterator[None]:
        """Turn SQLite errors raised inside the block into one-line messages that name this file."""
        try:
            yield
        except sqlite3.IntegrityError as exc:
            raise ToolError(f"Refused, nothing was changed: {exc}.") from exc
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc) or "busy" in str(exc):
                raise StoreBusy(f"{_shown(self.path)} is busy ({exc}). Try again in a moment.") from exc
            raise
        except sqlite3.DatabaseError as exc:
            raise StoreDamaged(f"{_shown(self.path)} is damaged ({exc}); restore it with `dmem restore`.") from exc

    @contextlib.contextmanager
    def no_wait(self) -> Iterator[None]:
        """Inside the block, a lock held by another session fails at once (StoreBusy) instead of being waited for."""
        self.conn.execute("PRAGMA busy_timeout=0")
        try:
            yield
        finally:
            self.conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")

    def meta_get(self, key: str, default: Any = None) -> Any:
        """A value from the meta table, or `default`."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return default if row is None else json.loads(row[0])

    def meta_put(self, key: str, value: Any) -> None:
        """Store a value in the meta table (inside a write transaction)."""
        self.conn.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                          (key, events.dump(value)))

    def close(self) -> None:
        """Close the connection."""
        self.conn.close()


def connect(path: Path) -> sqlite3.Connection:
    """A connection with the durability and integrity settings the database needs."""
    conn = sqlite3.connect(path, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000)
    conn.row_factory = sqlite3.Row
    try:
        for pragma in (f"busy_timeout={BUSY_TIMEOUT_MS}", "foreign_keys=ON", "synchronous=FULL", "secure_delete=ON"):
            conn.execute(f"PRAGMA {pragma}")
    except BaseException:
        conn.close()  # a damaged file fails here, after the connection is already open
        raise
    return conn


def open_store(path: Path, create: bool = False) -> Store:
    """Open (and, with `create`, make) a database file, bringing its schema to the current version.

    Raises:
        StoreError: the file is missing (without `create`), damaged, busy, or from a newer version.
    """
    in_memory = str(path) == ":memory:"
    if not in_memory and not path.exists() and not create:
        raise StoreError(f"No database at {_shown(path)}. Run `dmem init`, or restore it with `dmem restore`.")
    if not in_memory:
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        store = Store(path, connect(path))
    except sqlite3.DatabaseError as exc:
        raise StoreDamaged(f"{_shown(path)} is damaged ({exc}); restore it with `dmem restore`.") from exc
    try:
        with store.errors():
            _ensure_schema(store)
    except BaseException:
        store.close()
        raise
    return store


@contextlib.contextmanager
def opened(create: bool = False) -> Iterator[Store]:
    """The data home's database, closed at the end of the block."""
    store = open_store(base.db_path(), create)
    try:
        yield store
    finally:
        store.close()


def version_of(conn: sqlite3.Connection) -> int:
    """The schema version recorded in the file."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _newer(store: Store) -> NewerStore:
    return NewerStore(f"{_shown(store.path)} was written by a newer version of decision-memory. Update it; nothing "
                      "was changed.")


def _ensure_schema(store: Store) -> None:
    """Create the tables of a new file, or rebuild the derived tables of an older one (design D14)."""
    if version_of(store.conn) > schema.VERSION:
        raise _newer(store)
    store.conn.execute("PRAGMA journal_mode=WAL")   # changes the file header, so only after the version check
    if version_of(store.conn) == schema.VERSION:
        return
    with store.transaction(write=True) as conn:
        current = version_of(conn)                  # read again under the write lock
        if current == schema.VERSION:
            return
        if current > schema.VERSION:
            raise _newer(store)
        schema.create_events(conn)
        rebuild_derived(store)
        conn.execute(f"PRAGMA user_version = {schema.VERSION}")


def apply(conn: sqlite3.Connection, event: events.Event) -> None:
    """Apply any event (registry or decision) to the derived tables.

    Raises:
        ValueError: the event type is unknown to this version.
    """
    handler = registry.HANDLERS.get(event["type"])
    if handler is None:
        ledger.apply(conn, event)
    else:
        handler(conn, event)


def rebuild_derived(store: Store) -> int:
    """Drop and recreate every derived table and replay every event into them (inside the caller's transaction);
    return how many events were replayed."""
    schema.drop_derived(store.conn)
    schema.create_derived(store.conn)
    return events.replay(store.conn, apply, _shown(store.path))


def quick_check(store: Store) -> str | None:
    """None when SQLite's quick integrity check passes, else the first problem it reports."""
    try:
        result = store.conn.execute("PRAGMA quick_check").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        return str(exc)
    return None if result == "ok" else str(result)


def canonical_dump(store: Store) -> str:
    """Every derived table as sorted JSON: identical for identical contents, whatever order rows were written in."""
    out: dict[str, list[list[Any]]] = {}
    for table in schema.derived_tables():
        columns = [r[1] for r in store.conn.execute(f'PRAGMA table_info("{table}")') if r[1] != "rid"]
        rows = store.conn.execute(f'SELECT {", ".join(columns)} FROM "{table}"').fetchall()
        out[table] = sorted(([*r] for r in rows), key=lambda r: json.dumps(r, default=str))
    return json.dumps(out, sort_keys=True, ensure_ascii=False, default=str)
