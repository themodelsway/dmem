import sqlite3
import unittest

from dmem import base, operations, schema, stores
from tests.support import StoreCase, opened_files, sample_draft


class AppendOnlyTests(StoreCase):
    def test_update_or_delete_of_events_is_refused(self):
        operations.record(self.a, sample_draft(), self.git)
        (project_dir,) = list(base.projects_dir().iterdir())
        conn = sqlite3.connect(project_dir / "store.sqlite")
        for statement in ("UPDATE events SET type = 'x'", "DELETE FROM events"):
            with self.subTest(statement=statement), self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                conn.execute(statement)
        conn.close()


class OpenTests(StoreCase):
    def test_damaged_store_names_the_file(self):
        path = base.home() / "projects" / "P-BROKEN" / "store.sqlite"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"this is not a database at all, just text" * 100)
        with self.assertRaises(stores.StoreDamaged) as caught:
            stores.open_store(path, "project")
        self.assertIn("P-BROKEN", str(caught.exception))
        self.assertIn("dmem restore", str(caught.exception))

    def test_missing_store_without_create(self):
        with self.assertRaisesRegex(stores.StoreError, "No store at"):
            stores.open_store(base.home() / "nope.sqlite", "project")

    def test_newer_store_is_refused_unchanged(self):
        path = base.home() / "newer.sqlite"
        conn = sqlite3.connect(path)
        conn.execute(f"PRAGMA user_version = {schema.VERSION['project'] + 1}")
        conn.close()
        before = path.read_bytes()
        with self.assertRaises(stores.NewerStore):
            stores.open_store(path, "project")
        self.assertEqual(path.read_bytes(), before)

    def test_pragmas(self):
        store = stores.open_store(base.home() / "p.sqlite", "project", create=True)
        try:
            self.assertEqual(store.conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(store.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(store.conn.execute("PRAGMA secure_delete").fetchone()[0], 1)
        finally:
            store.close()


class OpenForTests(StoreCase):
    def test_open_for_opens_only_the_viewer_store_the_commons_and_the_registry(self):
        record_a = operations.record(self.a, sample_draft(), self.git)
        operations.record(self.b, sample_draft(), self.git)
        with stores.open_for(None) as probe:
            ids = [p for p in stores.project_ids_on_disk()]
            del probe
        project_a = next(p for p in ids if (base.project_store_path(p)).exists() and record_a)
        with opened_files() as seen, stores.open_for(project_a) as opened:
            self.assertIsNotNone(opened.own)
        touched = {s for s in seen if s.endswith(".sqlite")}
        self.assertEqual(touched, {str(base.registry_path()), str(base.commons_path()), str(base.project_store_path(project_a))})


if __name__ == "__main__":
    unittest.main()
