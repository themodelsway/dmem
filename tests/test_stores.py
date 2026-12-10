import sqlite3
import unittest

from dmem import base, operations, schema, stores
from tests.support import StoreCase, opened_files, sample_draft


class AppendOnlyTests(StoreCase):
    def test_update_or_delete_of_events_is_refused(self):
        operations.record(self.a, sample_draft())
        conn = sqlite3.connect(base.db_path())
        for statement in ("UPDATE events SET type = 'x'", "DELETE FROM events"):
            with self.subTest(statement=statement), self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                conn.execute(statement)
        conn.close()


class OpenTests(StoreCase):
    def test_damaged_store_names_the_file(self):
        path = base.home() / "broken" / "dmem.sqlite"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"this is not a database at all, just text" * 100)
        with self.assertRaises(stores.StoreDamaged) as caught:
            stores.open_store(path)
        self.assertIn("broken", str(caught.exception))
        self.assertIn("dmem restore", str(caught.exception))

    def test_missing_store_without_create(self):
        with self.assertRaisesRegex(stores.StoreError, "No database at"):
            stores.open_store(base.home() / "nope.sqlite")

    def test_newer_store_is_refused_unchanged(self):
        path = base.home() / "newer.sqlite"
        conn = sqlite3.connect(path)
        conn.execute(f"PRAGMA user_version = {schema.VERSION + 1}")
        conn.close()
        before = path.read_bytes()
        with self.assertRaises(stores.NewerStore):
            stores.open_store(path)
        self.assertEqual(path.read_bytes(), before)

    def test_pragmas(self):
        store = stores.open_store(base.home() / "p.sqlite", create=True)
        try:
            self.assertEqual(store.conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(store.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(store.conn.execute("PRAGMA secure_delete").fetchone()[0], 1)
        finally:
            store.close()


class OneFileTests(StoreCase):
    def test_every_command_opens_only_the_one_database_file(self):
        operations.record(self.b, sample_draft())
        with opened_files() as seen:
            operations.record(self.a, sample_draft())
        touched = {s for s in seen if ".sqlite" in s}
        self.assertEqual(touched, {str(base.db_path())})


if __name__ == "__main__":
    unittest.main()
