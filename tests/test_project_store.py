import json
import unittest

from dmem import events, project_store, stores
from tests.store.support import new_store, record
from tests.support import HomeCase, fixed_time


class ApplyTests(HomeCase):
    def setUp(self):
        super().setUp()
        self.store = new_store()
        self.addCleanup(self.store.close)

    def test_recorded_builds_the_graph(self):
        decision_id = record(self.store, topics=["area-a/item-a", "topic-b"])
        row = project_store.decision(self.store.conn, decision_id)
        assert row is not None
        self.assertEqual((row["status"], row["review"], row["primary_topic"]), ("accepted", "confirmed", "area-a/item-a"))
        self.assertEqual(row["topics"], ["area-a/item-a", "topic-b"])
        self.assertEqual(project_store.descendants(self.store.conn, "area-a"), ["area-a", "area-a/item-a"])
        self.assertEqual(project_store.context_name(self.store.conn, row["context_id"]), "general")

    def test_supersede_closes_the_target(self):
        with fixed_time("2026-03-02T09:00:00+00:00"):
            old = record(self.store, decided_at="2026-03-02")
            new = record(self.store, decided_at="2026-11-27", links=[{"kind": "supersedes", "to": old}])
        row = project_store.decision(self.store.conn, old)
        assert row is not None
        self.assertEqual((row["status"], row["valid_until"]), ("superseded", "2026-11-27T00:00:00+00:00"))
        self.assertEqual(project_store.links_of(self.store.conn, old), {"superseded_by": [new]})
        self.assertEqual(project_store.history(self.store.conn, old)[0]["kind"], "recorded")

    def test_reapplying_an_event_changes_nothing(self):
        record(self.store)
        before = stores.canonical_dump(self.store)
        with self.store.transaction() as conn:
            for event in list(events.read(conn)):
                project_store.apply(conn, event)
        self.assertEqual(stores.canonical_dump(self.store), before)


class RebuildTests(HomeCase):
    def test_rebuild_gives_identical_tables(self):
        store = new_store()
        self.addCleanup(store.close)
        first = record(store)
        record(store, title="Second", links=[{"kind": "supersedes", "to": first}])
        before = stores.canonical_dump(store)
        with store.transaction():
            stores.rebuild_derived(store)
        self.assertEqual(stores.canonical_dump(store), before)
        self.assertNotIn("rid", json.loads(before)["decisions"][0])


if __name__ == "__main__":
    unittest.main()
