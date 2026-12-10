import unittest
from unittest import mock

from dmem import operations, schema, search, stores
from dmem.ledger import Scope
from tests.store.support import database
from tests.support import StoreCase, project_id, sample_draft


class SearchCase(StoreCase):
    def setUp(self):
        super().setUp()
        operations.record(self.a, [
            sample_draft(title="Refresh tokens last one day", problem="How long should refresh tokens live?",
                         decision="1-day refresh tokens", topics=["auth/tokens"]),
            sample_draft(title="Option A for sync", topics=["area-a/item-a"]),
            sample_draft(title="Intake in front of workers", decision="Option B routes to the workers",
                         topics=["area-a/item-b"]),
            sample_draft(title="Token budget for beta", problem="How many tokens per eval run?",
                         decision="Cap at 50k tokens", topics=["cost"]),
        ])
        self.store = database()
        self.addCleanup(self.store.close)
        self.scope = Scope(own=(project_id(self.a),))

    def titles(self, **filters):
        rows = search.candidates(self.store.conn, self.scope, search.Filters(**filters))
        return [r["title"] for r in sorted(rows, key=lambda r: -r["text_score"])]


class FilterBeforeLimitTests(StoreCase):
    def setUp(self):
        super().setUp()
        crowd = [sample_draft(title=f"Queue choice {n}", problem="How should the queue run?",
                              decision="Queue jobs in the queue table.", topics=["topic-b"])
                 for n in range(search.TEXT_LIMIT + 1)]
        target = sample_draft(title="Option for workers", decision="Workers read one queue at a time, in order.",
                              topics=["topic-z"])
        operations.record(self.a, [*crowd, target])
        self.store = database()
        self.addCleanup(self.store.close)
        self.scope = Scope(own=(project_id(self.a),))

    def test_a_weak_text_match_that_passes_the_filter_is_kept(self):
        for fts in (True, False):
            with self.subTest(fts=fts), mock.patch.object(search, "has_fts", return_value=fts):
                rows = search.candidates(self.store.conn, self.scope, search.Filters(query="queue", topic="topic-z"))
                self.assertEqual([r["title"] for r in rows], ["Option for workers"])

    def test_the_limit_counts_only_rows_that_pass_the_filters(self):
        rows = search.candidates(self.store.conn, self.scope, search.Filters(query="queue"))
        self.assertEqual(len(rows), search.TEXT_LIMIT)


class TextTests(SearchCase):
    def test_keyword_query_finds_by_prefix_and_ranks(self):
        found = self.titles(query="refresh token lifetime")
        self.assertEqual(found[0], "Refresh tokens last one day")
        self.assertIn("Token budget for beta", found)
        self.assertNotIn("Option A for sync", found)

    def test_problem_filter_searches_the_problem_only(self):
        self.assertEqual(self.titles(problem="eval"), ["Token budget for beta"])

    def test_fallback_ranks_the_same_way(self):
        fts = search.match_scores(self.store.conn, self.scope, "refresh token lifetime")
        fallback = search.fallback_scores(self.store.conn, self.scope, "refresh token lifetime")
        self.assertEqual(set(fts), set(fallback))
        self.assertEqual(max(fts, key=fts.get), max(fallback, key=fallback.get))

    def test_query_without_terms(self):
        self.assertEqual(self.titles(query="?!"), [])


class TopicTests(SearchCase):
    def test_parent_topic_includes_children(self):
        self.assertEqual(sorted(self.titles(topic="area-a")), ["Intake in front of workers", "Option A for sync"])

    def test_leaf_topic(self):
        self.assertEqual(self.titles(topic="area-a/item-a"), ["Option A for sync"])


class NoFtsTests(StoreCase):
    def test_store_without_fts5_still_searches(self):
        operations.record(self.b, sample_draft(title="Refresh tokens last one day"))
        with mock.patch.object(schema, "fts5_available", return_value=False), stores.opened() as store:
            with store.transaction():
                stores.rebuild_derived(store)
            self.assertFalse(search.has_fts(store.conn))
            rows = search.candidates(store.conn, Scope(own=(project_id(self.b),)), search.Filters(query="refresh"))
            self.assertEqual([r["title"] for r in rows], ["Refresh tokens last one day"])


class ScopeTests(StoreCase):
    def setUp(self):
        super().setUp()
        operations.record(self.a, sample_draft(title="Alpha tech"))
        operations.record(self.b, [sample_draft(title="Beta tech"), sample_draft(title="Beta private", scope="project"),
                                   sample_draft(title="Beta gone")])
        operations.retract(self.b, operations.record(self.b, sample_draft(title="Beta retracted"))[0]["id"])
        self.alpha, self.beta = project_id(self.a), project_id(self.b)

    def titles(self, scope, **filters):
        with stores.opened() as store:
            return sorted(r["title"] for r in search.candidates(store.conn, scope, search.Filters(status="any", **filters)))

    def test_a_scope_never_selects_another_projects_rows(self):
        self.assertEqual(self.titles(Scope(own=(self.alpha,))), ["Alpha tech"])
        self.assertEqual(self.titles(Scope()), [])
        self.assertEqual(self.titles(Scope(own=(self.alpha,)), query="beta"), [])

    def test_a_shared_scope_holds_only_live_tech_decisions_of_a_sharing_project(self):
        self.assertEqual(self.titles(Scope(shared=(self.beta,))), ["Beta gone", "Beta tech"])
        with stores.opened() as store:
            operations.set_sharing(store, {"id": self.beta, "sharing": "tech"}, "none")
        self.assertEqual(self.titles(Scope(shared=(self.beta,))), [])


if __name__ == "__main__":
    unittest.main()
