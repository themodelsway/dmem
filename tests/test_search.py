import unittest
from unittest import mock

from dmem import schema, search
from tests.store.support import new_store, record
from tests.support import HomeCase


class SearchCase(HomeCase):
    def setUp(self):
        super().setUp()
        self.store = new_store()
        self.addCleanup(self.store.close)
        record(self.store, title="Refresh tokens last one day", problem="How long should refresh tokens live?",
               decision="1-day refresh tokens", topics=["auth/tokens"])
        record(self.store, title="Option A for sync", topics=["area-a/item-a"])
        record(self.store, title="Intake in front of workers", decision="Option B routes to the workers",
               topics=["area-a/item-b"])
        record(self.store, title="Token budget for beta", problem="How many tokens per eval run?",
               decision="Cap at 50k tokens", topics=["cost"])

    def titles(self, **filters):
        rows = search.candidates(self.store.conn, "project", search.Filters(**filters))
        return [r["title"] for r in sorted(rows, key=lambda r: -r["text_score"])]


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


class NoFtsTests(HomeCase):
    def test_store_without_fts5_still_searches(self):
        with mock.patch.object(schema, "fts5_available", return_value=False):
            store = new_store("P-NOFTS")
        self.addCleanup(store.close)
        record(store, title="Refresh tokens last one day")
        self.assertFalse(search.has_fts(store.conn, "project"))
        rows = search.candidates(store.conn, "project", search.Filters(query="refresh"))
        self.assertEqual([r["title"] for r in rows], ["Refresh tokens last one day"])


if __name__ == "__main__":
    unittest.main()
