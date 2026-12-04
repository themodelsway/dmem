import unittest
from unittest import mock

from dmem import operations, schema, search
from tests.store.support import project_store
from tests.support import StoreCase, sample_draft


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
        ], self.git)
        self.store = project_store(self.a, self.git)
        self.addCleanup(self.store.close)

    def titles(self, **filters):
        rows = search.candidates(self.store.conn, "project", search.Filters(**filters))
        return [r["title"] for r in sorted(rows, key=lambda r: -r["text_score"])]


class FilterBeforeLimitTests(StoreCase):
    def setUp(self):
        super().setUp()
        crowd = [sample_draft(title=f"Queue choice {n}", problem="How should the queue run?",
                              decision="Queue jobs in the queue table.", topics=["topic-b"])
                 for n in range(search.TEXT_LIMIT + 1)]
        target = sample_draft(title="Option for workers", decision="Workers read one queue at a time, in order.",
                              topics=["topic-z"])
        operations.record(self.a, [*crowd, target], self.git)
        self.store = project_store(self.a, self.git)
        self.addCleanup(self.store.close)

    def test_a_weak_text_match_that_passes_the_filter_is_kept(self):
        for fts in (True, False):
            with self.subTest(fts=fts), mock.patch.object(search, "has_fts", return_value=fts):
                rows = search.candidates(self.store.conn, "project", search.Filters(query="queue", topic="topic-z"))
                self.assertEqual([r["title"] for r in rows], ["Option for workers"])

    def test_the_limit_counts_only_rows_that_pass_the_filters(self):
        rows = search.candidates(self.store.conn, "project", search.Filters(query="queue"))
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
        fts = search.match_scores(self.store.conn, "project", "refresh token lifetime")
        fallback = search.fallback_scores(self.store.conn, "project", "refresh token lifetime")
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
        with mock.patch.object(schema, "fts5_available", return_value=False):
            operations.record(self.b, sample_draft(title="Refresh tokens last one day"), self.git)
            store = project_store(self.b, self.git)
        try:
            self.assertFalse(search.has_fts(store.conn, "project"))
            rows = search.candidates(store.conn, "project", search.Filters(query="refresh"))
            self.assertEqual([r["title"] for r in rows], ["Refresh tokens last one day"])
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
