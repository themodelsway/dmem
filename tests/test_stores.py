import sqlite3
import unittest

from dmem import base, events, schema, stores
from tests.store.support import new_store, record
from tests.support import HomeCase


class AppendOnlyTests(HomeCase):
    def test_update_or_delete_of_events_is_refused(self):
        store = new_store()
        record(store)
        store.close()
        conn = sqlite3.connect(base.project_store_path("P-TEST"))
        for statement in ("UPDATE events SET type = 'x'", "DELETE FROM events"):
            with self.subTest(statement=statement), self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                conn.execute(statement)
        conn.close()


class OpenTests(HomeCase):
    def test_damaged_store_names_the_file(self):
        path = base.home() / "projects" / "P-BROKEN" / "store.sqlite"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"this is not a database at all, just text" * 100)
        with self.assertRaises(stores.StoreDamaged) as caught:
            stores.open_store(path, "project")
        self.assertIn("P-BROKEN", str(caught.exception))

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


class TransactionTests(HomeCase):
    def test_failure_during_apply_stores_neither_event_nor_rows(self):
        store = new_store()
        self.addCleanup(store.close)
        with self.assertRaises(ValueError), store.transaction() as conn:
            events.append(conn, "decision.unknown", None, {}, stores.applier("project"))
        self.assertEqual(store.conn.execute("SELECT count(*) FROM events").fetchone()[0], 0)


class OpenForTests(HomeCase):
    def test_open_for_opens_only_the_viewer_store_the_commons_and_the_registry(self):
        for store in (*stores.open_shared(create=True), new_store("P-A"), new_store("P-B")):
            store.close()
        with stores.open_for("P-B") as opened:
            assert opened.own is not None
            self.assertEqual(opened.own.path, base.project_store_path("P-B"))
            self.assertEqual((opened.registry.kind, opened.commons.kind), ("registry", "commons"))


if __name__ == "__main__":
    unittest.main()
