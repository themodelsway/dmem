"""Helpers for the store tests: reading a project's store and replaying its events into another store."""
from pathlib import Path

from dmem import base, events, operations, stores
from dmem.stores import Store


def project_store(folder: Path, git) -> Store:
    """The open store of the project that `folder` belongs to (the caller closes it)."""
    registry_store, commons_store = stores.open_shared()
    try:
        project_id = operations.find_project(registry_store, operations.projects.resolve(folder, git))
    finally:
        registry_store.close()
        commons_store.close()
    assert project_id is not None
    return stores.open_store(base.project_store_path(project_id), "project")


def replay_into(source: Store, target_path: Path | str) -> Store:
    """A new project store at `target_path` (":memory:" allowed) holding a copy of `source`'s events, applied."""
    target = stores.open_store(Path(target_path), "project", create=True)
    with target.transaction() as conn:
        for event in events.read(source.conn):
            conn.execute("INSERT INTO events(seq, id, v, at, type, subject, data) VALUES(?, ?, ?, ?, ?, ?, ?)",
                         (event["seq"], event["id"], event["v"], event["at"], event["type"], event["subject"],
                          events.dump(event["data"])))
        stores.rebuild_derived(target)
    return target
