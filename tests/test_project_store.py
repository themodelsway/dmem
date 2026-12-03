import json
import unittest

from dmem import events, operations, project_store, stores
from tests.store.support import project_store as open_project
from tests.support import StoreCase, fixed_time, sample_draft


class ApplyTests(StoreCase):
    def record(self, **changes):
        return operations.record(self.a, sample_draft(**changes), self.git)[0]["id"]

    def test_recorded_builds_the_graph(self):
        decision_id = self.record(topics=["area-a/item-a", "topic-b"], actors=[{"kind": "agent", "name": "claude-code"}])
        store = open_project(self.a, self.git)
        try:
            row = project_store.decision(store.conn, decision_id)
            assert row is not None
            self.assertEqual((row["status"], row["review"], row["primary_topic"]), ("accepted", "confirmed", "area-a/item-a"))
            self.assertEqual(row["topics"], ["area-a/item-a", "topic-b"])
            self.assertEqual(project_store.descendants(store.conn, "area-a"), ["area-a", "area-a/item-a"])
            self.assertEqual(project_store.context_name(store.conn, row["context_id"]), "general")
            roles = {(a["kind"], a["role"]) for a in project_store.actors_of(store.conn, decision_id)}
            self.assertEqual(roles, {("agent", "proposed"), ("human", "approved")})
            self.assertEqual(project_store.source(store.conn, row["source_id"]), {"kind": "manual"})
        finally:
            store.close()

    def test_supersede_closes_the_target(self):
        with fixed_time("2026-03-02T09:00:00+00:00"):
            old = self.record(decided_at="2026-03-02")
            new = self.record(decided_at="2026-11-27", links=[{"kind": "supersedes", "to": old}])
        store = open_project(self.a, self.git)
        try:
            row = project_store.decision(store.conn, old)
            assert row is not None
            self.assertEqual((row["status"], row["valid_until"]), ("superseded", "2026-11-27T00:00:00+00:00"))
            self.assertEqual(project_store.links_of(store.conn, old), {"superseded_by": [new]})
            self.assertEqual(project_store.links_of(store.conn, new), {"supersedes": [old]})
        finally:
            store.close()

    def test_edit_deprecate_retract_and_history(self):
        decision_id = self.record()
        operations.edit(self.a, decision_id, "why", "Better reason.", self.git)
        operations.edit(self.a, decision_id, "topics", "area-a/item-a, topic-c", self.git)
        operations.deprecate(self.a, decision_id, "service retired", "2026-12-01", self.git)
        other = self.record(title="Another")
        operations.retract(self.a, other, self.git)
        store = open_project(self.a, self.git)
        try:
            row = project_store.decision(store.conn, decision_id)
            assert row is not None
            self.assertEqual((row["why"], row["topics"], row["status"], row["note"], row["valid_until"]),
                             ("Better reason.", ["area-a/item-a", "topic-c"], "deprecated", "service retired",
                              "2026-12-01T00:00:00+00:00"))
            kinds = [h["kind"] for h in project_store.history(store.conn, decision_id)]
            self.assertEqual(kinds, ["recorded", "edited", "edited", "deprecated"])
            self.assertEqual(project_store.history(store.conn, decision_id)[1]["old"],
                             "Option B needs a server nobody runs.")
            self.assertEqual(project_store.decision(store.conn, other)["status"], "retracted")  # type: ignore[index]
        finally:
            store.close()

    def test_problem_edit_relinks(self):
        first = self.record(problem="How to sync runs?")
        second = self.record(problem="How to cache results?")
        operations.edit(self.a, second, "problem", "how to  SYNC runs?", self.git)
        store = open_project(self.a, self.git)
        try:
            p1 = project_store.decision(store.conn, first)["problem_id"]  # type: ignore[index]
            p2 = project_store.decision(store.conn, second)["problem_id"]  # type: ignore[index]
            self.assertEqual(p1, p2)
        finally:
            store.close()

    def test_reapplying_an_event_changes_nothing(self):
        decision_id = self.record()
        operations.edit(self.a, decision_id, "title", "Renamed", self.git)
        store = open_project(self.a, self.git)
        try:
            before = stores.canonical_dump(store)
            with store.transaction() as conn:
                for event in list(events.read(conn)):
                    project_store.apply(conn, event)
            self.assertEqual(stores.canonical_dump(store), before)
        finally:
            store.close()


class RebuildTests(StoreCase):
    def test_rebuild_gives_identical_tables(self):
        first = operations.record(self.a, sample_draft(), self.git)[0]["id"]
        second = operations.record(self.a, sample_draft(links=[{"kind": "supersedes", "to": first}]), self.git)[0]["id"]
        operations.edit(self.a, second, "consequences", "Fairness lives in SQL.", self.git)
        third = operations.record(self.a, sample_draft(title="Third"), self.git)[0]["id"]
        operations.deprecate(self.a, second, None, None, self.git)
        operations.retract(self.a, third, self.git)
        store = open_project(self.a, self.git)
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
