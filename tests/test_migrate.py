"""The one-time move from the earlier layout (one store per project) into the one database file."""
import json
import os
import sqlite3
from contextlib import closing
import tempfile
from pathlib import Path

from dmem import base, binding, events, operations, registry, stores
from tests.support import HomeCase, sample_draft

OLD_EVENTS = "CREATE TABLE events(seq INTEGER PRIMARY KEY, id TEXT, v INTEGER, at TEXT, type TEXT, subject TEXT, data TEXT)"


def old_store(path: Path, rows: list[tuple[str, str, str, str | None, dict]], meta: dict | None = None) -> None:
    """An earlier-layout store holding these events (id, at, type, subject, data)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(OLD_EVENTS)
        conn.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
        conn.executemany("INSERT INTO events(id, v, at, type, subject, data) VALUES(?, 1, ?, ?, ?, ?)",
                         [(i, at, t, s, json.dumps(d)) for i, at, t, s, d in rows])
        for key, value in (meta or {}).items():
            conn.execute("INSERT INTO meta(key, value) VALUES(?, ?)", (key, json.dumps(value)))


class MoveTests(HomeCase):
    def recorded_event(self) -> dict:
        """A real `decision.recorded` event's data, made in a throw-away home."""
        previous = os.environ["DMEM_HOME"]
        os.environ["DMEM_HOME"] = tempfile.mkdtemp(prefix="dmem-source-")
        try:
            folder = base.home() / "w"
            folder.mkdir()
            operations.init_home()
            binding.init(folder)
            operations.record(folder, sample_draft(title="Moved choice"))
            with stores.opened() as store:
                return next(e for e in events.read(store.conn) if e["type"] == "decision.recorded")["data"]
        finally:
            os.environ["DMEM_HOME"] = previous

    def test_init_moves_every_project_with_its_folder_and_keeps_the_old_files(self):
        data = self.recorded_event()
        folder = self.home / "work" / "alpha"
        folder.mkdir(parents=True)
        old_store(base.legacy_registry_path(), [
            ("E-1", "2026-01-01T00:00:00+00:00", "project.seen", "P-A",
             {"id": "P-A", "name": "alpha", "roots": [], "strength": "weak", "path": str(folder.resolve())}),
            ("E-2", "2026-01-02T00:00:00+00:00", "project.updated", "P-A",
             {"id": "P-A", "field": "remote", "value": "example.com/x"})])
        old_store(self.home / "projects" / "P-A" / "store.sqlite",
                  [("E-3", "2026-01-03T00:00:00+00:00", "decision.recorded", data["decision"]["id"], data)],
                  meta={"harvest": {"done": ["W-1"], "files": {}}})
        self.assertFalse(base.db_path().exists())
        created, moved = operations.init_home()
        self.assertEqual((created, moved), (True, 1))
        with stores.opened() as store:
            self.assertEqual(registry.by_path(store.conn, str(folder.resolve())), "P-A")
            title = store.conn.execute("SELECT title FROM decisions WHERE project_id = 'P-A'").fetchone()[0]
            state = store.conn.execute("SELECT value FROM project_meta WHERE project_id = 'P-A'").fetchone()[0]
        self.assertEqual((title, json.loads(state)["done"]), ("Moved choice", ["W-1"]))
        self.assertFalse(base.legacy_registry_path().exists())
        (kept,) = [p for p in base.backups_dir().iterdir() if p.name.endswith("earlier-layout")]
        self.assertTrue((kept / "registry.sqlite").exists())
        self.assertTrue((kept / "projects" / "P-A" / "store.sqlite").exists())

    def test_commands_ask_for_init_while_the_old_layout_is_there(self):
        old_store(base.legacy_registry_path(), [])
        with self.assertRaisesRegex(Exception, "earlier layout"):
            operations.require_init()
