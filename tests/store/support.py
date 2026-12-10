"""Helpers for the store tests: opening the database and replaying its events into another database."""
from pathlib import Path

from dmem import base, events, stores
from dmem.stores import Store


def database() -> Store:
    """The data home's open database (the caller closes it)."""
    return stores.open_store(base.db_path())


def replay_into(source: Store, target_path: Path | str) -> Store:
    """A new database at `target_path` (":memory:" allowed) holding a copy of `source`'s events, applied."""
    target = stores.open_store(Path(target_path), create=True)
    with target.transaction() as conn:
        for event in events.read(source.conn):
            events.insert(conn, event)
        stores.rebuild_derived(target)
    return target
