"""The storage contract (graph-store spec), checked on the data home's file and on an in-memory database fed the
same events."""
import unittest

from dmem import binding, ledger, operations, search, stores
from dmem.ledger import Scope
from tests.store.support import database, replay_into
from tests.support import StoreCase, project_id, sample_draft, worktree


class ContractTests(StoreCase):
    def setUp(self):
        super().setUp()
        main = self.home / "work" / "main"
        self.feature = worktree(self, main, self.home / "work" / "feature")
        binding.init(self.feature)
        operations.record(main, [
            sample_draft(problem="How should nodes sync records?", topics=["area-a/item-a", "topic-b"],
                         title="Refresh tokens last one day"),
            sample_draft(problem="how should NODES sync   records?", topics=["area-a/item-b"]),
        ])
        operations.record(self.feature, sample_draft(title="Branch decision", topics=["topic-c"]))
        operations.record(self.b, sample_draft(problem="How should nodes sync records?"))
        self.pid = project_id(main)
        self.scope = Scope(own=(self.pid,))
        self.file_store = database()
        self.memory_store = replay_into(self.file_store, ":memory:")
        self.addCleanup(self.file_store.close)
        self.addCleanup(self.memory_store.close)

    def each_store(self):
        for name, store in (("file", self.file_store), ("memory", self.memory_store)):
            with self.subTest(store=name):
                yield store

    def rows(self, store, **filters):
        return search.candidates(store.conn, self.scope, search.Filters(**filters))

    def test_recorded_decision_is_linked(self):
        for store in self.each_store():
            (row,) = self.rows(store, topic="topic-b")
            self.assertTrue(row["problem_id"].startswith("PB-"))
            self.assertEqual(row["topics"], ["area-a/item-a", "topic-b"])
            self.assertTrue(ledger.actors_of(store.conn, self.pid, row["id"]))
            self.assertEqual(ledger.source(store.conn, self.pid, row["source_id"])["kind"], "manual")

    def test_problem_reuse_within_a_project_only(self):
        for store in self.each_store():
            problems = {r["problem_id"] for r in self.rows(store, topic="area-a")}
            self.assertEqual(len(problems), 1)
            other = search.candidates(store.conn, Scope(own=(project_id(self.b),)), search.Filters())
            self.assertNotIn(other[0]["problem_id"], problems)

    def test_a_worktree_is_its_main_checkouts_project_and_its_branch_names_the_context(self):
        for store in self.each_store():
            (row,) = self.rows(store, topic="topic-c")
            self.assertEqual(ledger.context_name(store.conn, self.pid, row["context_id"]), "feature-x")

    def test_keyword_query_and_parent_topic(self):
        for store in self.each_store():
            self.assertEqual([r["title"] for r in self.rows(store, query="refresh")], ["Refresh tokens last one day"])
            self.assertEqual(len(self.rows(store, topic="area-a")), 2)

    def test_same_events_give_the_same_dump(self):
        self.assertEqual(stores.canonical_dump(self.file_store), stores.canonical_dump(self.memory_store))


if __name__ == "__main__":
    unittest.main()
