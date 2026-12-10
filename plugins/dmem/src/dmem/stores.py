"""Opening the SQLite stores: durability settings, transactions, error handling, schema upkeep, and the isolation
guard that decides which files a command may open.

A command answering for one project opens exactly that project's store, the commons and the registry
(`open_for`); only owner commands that target every project use `open_all_projects`. Standard library only.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from dmem import base, events, schema
from dmem.base import ToolError, hide_home

BUSY_TIMEOUT_MS: Final[int] = 5000


class StoreError(ToolError):
    """A store could not be used (busy, damaged, missing or too new); nothing was changed."""

    troubleshoot = True


class StoreBusy(StoreError):
    """Another session held the store for longer than the busy timeout."""


class StoreDamaged(StoreError):
    """The file is not a readable store."""


class NewerStore(StoreError):
    """The store was written by a newer version of the program."""


def _shown(path: Path) -> str:
    return hide_home(str(path))


@dataclass
class Store:
    """One open store file."""

    path: Path
    kind: str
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
        """Turn SQLite errors raised inside the block into one-line messages that name this store."""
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
    """A connection with the durability and integrity settings every store needs."""
    conn = sqlite3.connect(path, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000)
    conn.row_factory = sqlite3.Row
    for pragma in (f"busy_timeout={BUSY_TIMEOUT_MS}", "foreign_keys=ON", "synchronous=FULL", "secure_delete=ON"):
        conn.execute(f"PRAGMA {pragma}")
    return conn


def open_store(path: Path, kind: str, create: bool = False) -> Store:
    """Open (and, with `create`, make) a store of the given kind, bringing its schema to the current version.

    Raises:
        StoreError: the file is missing (without `create`), damaged, busy, or from a newer version.
    """
    in_memory = str(path) == ":memory:"
    if not in_memory and not path.exists() and not create:
        raise StoreError(f"No store at {_shown(path)}. Run `dmem init`, or restore it with `dmem restore`.")
    if not in_memory:
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        store = Store(path, kind, connect(path))
    except sqlite3.DatabaseError as exc:
        raise StoreDamaged(f"{_shown(path)} is damaged ({exc}); restore it with `dmem restore`.") from exc
    try:
        with store.errors():
            _ensure_schema(store)
    except BaseException:
        store.close()
        raise
    return store


def version_of(conn: sqlite3.Connection) -> int:
    """The schema version recorded in the store."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _ensure_schema(store: Store) -> None:
    """Create the tables of a new store, or rebuild the derived tables of an older one (design D14)."""
    target = schema.VERSION[store.kind]
    if version_of(store.conn) > target:
        raise NewerStore(f"{_shown(store.path)} was written by a newer version of decision-memory. Update it; "
                         "nothing was changed.")
    store.conn.execute("PRAGMA journal_mode=WAL")   # changes the file header, so only after the version check
    if version_of(store.conn) == target:
        return
    with store.transaction(write=True) as conn:
        current = version_of(conn)                  # read again under the write lock
        if current == target:
            return
        if current > target:
            raise NewerStore(f"{_shown(store.path)} was written by a newer version of decision-memory. Update it; "
                             "nothing was changed.")
        if schema.has_events(store.kind):
            schema.create_events(conn)
        rebuild_derived(store)
        conn.execute(f"PRAGMA user_version = {target}")


def rebuild_derived(store: Store) -> int:
    """Drop and recreate the derived tables and replay every event into them (inside the caller's transaction).

    Returns how many events were replayed (0 for the commons, which has no events of its own). A project store
    also forgets how far its commons projection got, so the next command publishes the replayed state again.
    """
    if store.kind == "project":
        store.conn.execute("DELETE FROM meta WHERE key = ?", (schema.PROJECTION_MARKER,))
    schema.drop_derived(store.conn, store.kind)
    schema.create_derived(store.conn, store.kind)
    if not schema.has_events(store.kind):
        return 0
    return events.replay(store.conn, applier(store.kind), _shown(store.path))


def applier(kind: str) -> events.Applier:
    """The function that applies an event of this store kind to its derived tables."""
    # Imported here: the appliers use the stores' helpers, so importing them at module level would be a cycle.
    from dmem import project_store, registry  # pylint: disable=import-outside-toplevel
    return {"project": project_store.apply, "registry": registry.apply}[kind]


def quick_check(store: Store) -> str | None:
    """None when SQLite's quick integrity check passes, else the first problem it reports."""
    try:
        result = store.conn.execute("PRAGMA quick_check").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        return str(exc)
    return None if result == "ok" else str(result)


# ---------------------------------------------------------------- the isolation guard

@dataclass
class Stores:
    """The stores one command may use: the registry, the commons, and at most one project's own store."""

    registry: Store
    commons: Store
    own: Store | None
    project_id: str | None

    def close(self) -> None:
        """Close every open store."""
        for store in (self.own, self.commons, self.registry):
            if store is not None:
                store.close()


def open_shared(create: bool = False) -> tuple[Store, Store]:
    """(registry, commons): the two stores every command may open. The commons is derived data, so a missing one is
    recreated empty (each project then catches its projection up on its next command)."""
    registry = open_store(base.registry_path(), "registry", create)
    try:
        commons = open_store(base.commons_path(), "commons", create=True)
    except BaseException:
        registry.close()
        raise
    return registry, commons


@contextlib.contextmanager
def open_for(project_id: str | None, create_own: bool = False) -> Iterator[Stores]:
    """The stores a command answering for `project_id` may use: that project's store (when it has one, or with
    `create_own`), the commons and the registry. No other project's store is ever opened here."""
    registry, commons = open_shared()
    own: Store | None = None
    try:
        path = base.project_store_path(project_id) if project_id else None
        if path is not None and (create_own or path.exists()):
            own = open_store(path, "project", create=create_own)
        stores = Stores(registry, commons, own, project_id)
        yield stores
    finally:
        for store in (own, commons, registry):
            if store is not None:
                store.close()


def project_ids_on_disk() -> list[str]:
    """The ids of every project store folder under the data home."""
    folder = base.projects_dir()
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if (p / "store.sqlite").is_file())


def open_all_projects(each: Callable[[str, Store], None]) -> None:
    """Owner commands only: open every project store in turn and call `each(project_id, store)`."""
    for project_id in project_ids_on_disk():
        store = open_store(base.project_store_path(project_id), "project")
        try:
            each(project_id, store)
        finally:
            store.close()


def canonical_dump(store: Store) -> str:
    """Every derived table as sorted JSON: identical for identical contents, whatever order rows were written in."""
    out: dict[str, list[list[Any]]] = {}
    for table in schema.derived_tables(store.kind):
        columns = [r[1] for r in store.conn.execute(f'PRAGMA table_info("{table}")') if r[1] != "rid"]
        rows = store.conn.execute(f'SELECT {", ".join(columns)} FROM "{table}"').fetchall()
        out[table] = sorted(([*r] for r in rows), key=lambda r: json.dumps(r, default=str))
    return json.dumps(out, sort_keys=True, ensure_ascii=False, default=str)
