"""The storage contract (graph-store spec), checked on a file store and on an in-memory store fed the same events."""
import unittest

from dmem import base, operations, project_store, search, stores
from tests.store.support import project_store as open_project
from tests.store.support import replay_into
from tests.support import StoreCase, fake_repo, repos, sample_draft


class ContractTests(StoreCase):
    def setUp(self):
        super().setUp()
        self.feature = self.home / "work" / "feature"
        self.feature.mkdir()
        self.git = repos(fake_repo(self.a, ["ROOT-A"], "git@example.com:acme/alpha.git"),
                         fake_repo(self.b, ["ROOT-B"], "https://example.com/acme/beta"),
                         fake_repo(self.feature, ["ROOT-A"], "git@example.com:acme/alpha.git", branch="feature-x"))
        operations.record(self.a, [
            sample_draft(problem="How should nodes sync records?", topics=["area-a/item-a", "topic-b"],
                         title="Refresh tokens last one day"),
            sample_draft(problem="how should NODES sync   records?", topics=["area-a/item-b"]),
        ], self.git)
        operations.record(self.feature, sample_draft(title="Branch decision", topics=["topic-c"]), self.git)
        operations.record(self.b, sample_draft(problem="How should nodes sync records?"), self.git)
        self.file_store = open_project(self.a, self.git)
        self.memory_store = replay_into(self.file_store, ":memory:")
        self.addCleanup(self.file_store.close)
        self.addCleanup(self.memory_store.close)

    def each_store(self):
        for name, store in (("file", self.file_store), ("memory", self.memory_store)):
            with self.subTest(store=name):
                yield store

    def test_recorded_decision_is_linked(self):
        for store in self.each_store():
            (row,) = [r for r in search.candidates(store.conn, "project", search.Filters(topic="topic-b"))]
            self.assertTrue(row["problem_id"].startswith("PB-"))
            self.assertEqual(row["topics"], ["area-a/item-a", "topic-b"])
            self.assertTrue(project_store.actors_of(store.conn, row["id"]))
            self.assertEqual(project_store.source(store.conn, row["source_id"])["kind"], "manual")

    def test_problem_reuse_within_a_project(self):
        for store in self.each_store():
            problems = {r["problem_id"] for r in search.candidates(store.conn, "project", search.Filters(topic="area-a"))}
            self.assertEqual(len(problems), 1)

    def test_branch_names_the_context(self):
        for store in self.each_store():
            (row,) = search.candidates(store.conn, "project", search.Filters(topic="topic-c"))
            self.assertEqual(project_store.context_name(store.conn, row["context_id"]), "feature-x")

    def test_keyword_query_and_parent_topic(self):
        for store in self.each_store():
            self.assertEqual([r["title"] for r in search.candidates(store.conn, "project", search.Filters(query="refresh"))],
                             ["Refresh tokens last one day"])
            self.assertEqual(len(search.candidates(store.conn, "project", search.Filters(topic="area-a"))), 2)

    def test_same_events_give_the_same_dump(self):
        self.assertEqual(stores.canonical_dump(self.file_store), stores.canonical_dump(self.memory_store))

    def test_shared_problem_links_two_projects_in_the_commons(self):
        commons = stores.open_store(base.commons_path(), "commons")
        try:
            rows = commons.conn.execute("SELECT shared_problem_id, project_name FROM entries WHERE lower(problem) = ?",
                                        ("how should nodes sync records?",)).fetchall()
        finally:
            commons.close()
        self.assertEqual(len({r[0] for r in rows}), 1)
        self.assertEqual({r[1] for r in rows}, {"alpha", "beta"})


if __name__ == "__main__":
    unittest.main()
