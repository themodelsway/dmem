import json
import unittest

from dmem import events, operations, ledger, stores
from tests.store.support import database
from tests.support import StoreCase, project_id, fixed_time, sample_draft


class ApplyTests(StoreCase):
    @property
    def pid(self):
        return project_id(self.a)

    def record(self, **changes):
        return operations.record(self.a, sample_draft(**changes))[0]["id"]

    def test_recorded_builds_the_graph(self):
        decision_id = self.record(topics=["area-a/item-a", "topic-b"], actors=[{"kind": "agent", "name": "claude-code"}])
        store = database()
        try:
            row = ledger.decision(store.conn, self.pid, decision_id)
            assert row is not None
            self.assertEqual((row["status"], row["review"], row["primary_topic"]), ("accepted", "confirmed", "area-a/item-a"))
            self.assertEqual(row["topics"], ["area-a/item-a", "topic-b"])
            self.assertEqual(ledger.context_name(store.conn, self.pid, row["context_id"]), "general")
            roles = {(a["kind"], a["role"]) for a in ledger.actors_of(store.conn, self.pid, decision_id)}
            self.assertEqual(roles, {("agent", "proposed"), ("human", "approved")})
            self.assertEqual(ledger.source(store.conn, self.pid, row["source_id"]), {"kind": "manual"})
        finally:
            store.close()

    def test_supersede_closes_the_target(self):
        with fixed_time("2026-03-02T09:00:00+00:00"):
            old = self.record(decided_at="2026-03-02")
            new = self.record(decided_at="2026-11-27", links=[{"kind": "supersedes", "to": old}])
        store = database()
        try:
            row = ledger.decision(store.conn, self.pid, old)
            assert row is not None
            self.assertEqual((row["status"], row["valid_until"]), ("superseded", "2026-11-27T00:00:00+00:00"))
            self.assertEqual(ledger.links_of(store.conn, self.pid, old), {"superseded_by": [new]})
            self.assertEqual(ledger.links_of(store.conn, self.pid, new), {"supersedes": [old]})
        finally:
            store.close()

    def test_edit_deprecate_retract_and_history(self):
        decision_id = self.record()
        operations.edit(self.a, decision_id, "why", "Better reason.")
        operations.edit(self.a, decision_id, "topics", "area-a/item-a, topic-c")
        operations.deprecate(self.a, decision_id, "service retired", "2026-12-01")
        other = self.record(title="Another")
        operations.retract(self.a, other)
        store = database()
        try:
            row = ledger.decision(store.conn, self.pid, decision_id)
            assert row is not None
            self.assertEqual((row["why"], row["topics"], row["status"], row["note"], row["valid_until"]),
                             ("Better reason.", ["area-a/item-a", "topic-c"], "deprecated", "service retired",
                              "2026-12-01T00:00:00+00:00"))
            kinds = [h["kind"] for h in ledger.history(store.conn, self.pid, decision_id)]
            self.assertEqual(kinds, ["recorded", "edited", "edited", "deprecated"])
            self.assertEqual(ledger.history(store.conn, self.pid, decision_id)[1]["old"],
                             "Option B needs a server nobody runs.")
            self.assertEqual(ledger.decision(store.conn, self.pid, other)["status"], "retracted")  # type: ignore[index]
        finally:
            store.close()

    def test_problem_edit_relinks(self):
        first = self.record(problem="How to sync runs?")
        second = self.record(problem="How to cache results?")
        operations.edit(self.a, second, "problem", "how to  SYNC runs?")
        store = database()
        try:
            p1 = ledger.decision(store.conn, self.pid, first)["problem_id"]  # type: ignore[index]
            p2 = ledger.decision(store.conn, self.pid, second)["problem_id"]  # type: ignore[index]
            self.assertEqual(p1, p2)
        finally:
            store.close()

    def test_reapplying_an_event_changes_nothing(self):
        decision_id = self.record()
        operations.edit(self.a, decision_id, "title", "Renamed")
        store = database()
        try:
            before = stores.canonical_dump(store)
            with store.transaction() as conn:
                for event in list(events.read(conn)):
                    stores.apply(conn, event)
            self.assertEqual(stores.canonical_dump(store), before)
        finally:
            store.close()


class RebuildTests(StoreCase):
    @property
    def pid(self):
        return project_id(self.a)

    def test_rebuild_gives_identical_tables(self):
        first = operations.record(self.a, sample_draft())[0]["id"]
        second = operations.record(self.a, sample_draft(links=[{"kind": "supersedes", "to": first}]))[0]["id"]
        operations.edit(self.a, second, "consequences", "Fairness lives in SQL.")
        third = operations.record(self.a, sample_draft(title="Third"))[0]["id"]
        operations.deprecate(self.a, second, None, None)
        operations.retract(self.a, third)
        store = database()
        try:
            before = stores.canonical_dump(store)
            with store.transaction():
                stores.rebuild_derived(store)
            self.assertEqual(stores.canonical_dump(store), before)
            self.assertIn("Fairness lives in SQL.", before)
            self.assertNotIn("rid", json.loads(before)["decisions"][0])
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
