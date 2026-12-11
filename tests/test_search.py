import time
import unittest
from unittest import mock

from dmem import binding, curation, operations, schema, search, stores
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

    def test_fallback_scores_the_same(self):
        for text, column in (("refresh token lifetime", None), ("tokens eval", "problem")):
            with self.subTest(text=text):
                fts = search.text_scores(self.store.conn, self.scope, text, column)
                with mock.patch.object(search, "has_fts", return_value=False):
                    plain = search.text_scores(self.store.conn, self.scope, text, column)
                self.assertEqual(set(fts), set(plain))
                for key, score in fts.items():
                    self.assertAlmostEqual(score, plain[key])

    def test_results_carry_no_bookkeeping_columns(self):
        row = search.candidates(self.store.conn, self.scope, search.Filters(query="refresh"))[0]
        self.assertFalse({"rid", "words", "problem_words"} & set(row))

    def test_query_without_terms(self):
        self.assertEqual(self.titles(query="?!"), [])


class OtherProjectsTests(StoreCase):
    """project-isolation spec: another project's text never changes a score, an order or the text limit."""

    def setUp(self):
        super().setUp()
        operations.record(self.a, [
            sample_draft(title="Refresh tokens last one day", decision="Rotate the refresh token daily"),
            sample_draft(title="Queue for token checks", decision="One queue checks each token"),
            sample_draft(title="Cache the token lookups", problem="How often is a token read?")])
        operations.record(self.b, sample_draft(title="Shared token note", decision="Tokens are checked by the queue"))
        self.c = self.home / "work" / "gamma"
        self.c.mkdir()
        binding.init(self.c)
        self.scopes = {"own": Scope(own=(project_id(self.a),)),
                       "referring": Scope(own=(project_id(self.b),), shared=(project_id(self.a),))}

    def snapshot(self):
        out = {}
        with stores.opened() as store:
            for name, scope in self.scopes.items():
                for fts in (True, False):
                    with mock.patch.object(search, "has_fts", return_value=fts):
                        rows = search.candidates(store.conn, scope, search.Filters(query="refresh token queue"))
                        out[name, fts] = [(r["id"], round(r["text_score"], 9)) for r in rows]
        return out

    def test_adding_editing_and_deleting_private_text_elsewhere_changes_nothing(self):
        before = self.snapshot()
        noise = operations.record(self.c, [sample_draft(title=f"Token queue {n}", scope="project",
                                                        decision="token token queue refresh") for n in range(30)])
        self.assertEqual(self.snapshot(), before)
        operations.edit(self.c, noise[0]["id"], "title", "Refresh refresh refresh")
        self.assertEqual(self.snapshot(), before)
        curation.prune(self.c, [n["id"] for n in noise], {}, apply=True)
        self.assertEqual(self.snapshot(), before)


class RecentCapTests(StoreCase):
    """Recall scores only the newest `recent` text matches of each project, and says which projects had more."""

    def setUp(self):
        super().setUp()
        for folder, name in ((self.a, "Alpha"), (self.b, "Beta")):
            operations.record(folder, [sample_draft(title=f"{name} queue {day}", decided_at=f"2026-11-{day:02d}")
                                       for day in (1, 2, 3, 4, 5)])
        self.alpha, self.beta = project_id(self.a), project_id(self.b)

    def titles(self, scope, recent, capped):
        with stores.opened() as store:
            rows = search.candidates(store.conn, scope, search.Filters(query="queue", recent=recent), capped)
        return sorted(r["title"] for r in rows)

    def test_only_the_newest_matches_of_each_project_are_scored(self):
        for fts in (True, False):
            with self.subTest(fts=fts), mock.patch.object(search, "has_fts", return_value=fts):
                capped: set[str] = set()
                found = self.titles(Scope(own=(self.alpha,), shared=(self.beta,)), 2, capped)
                self.assertEqual(found, ["Alpha queue 4", "Alpha queue 5", "Beta queue 4", "Beta queue 5"])
                self.assertEqual(capped, {self.alpha, self.beta})

    def test_without_a_cap_or_under_it_every_match_counts(self):
        capped: set[str] = set()
        self.assertEqual(len(self.titles(Scope(own=(self.alpha,)), None, capped)), 5)
        self.assertEqual(len(self.titles(Scope(own=(self.alpha,)), 5, capped)), 5)
        self.assertEqual(capped, set())


class SpeedTests(StoreCase):
    def test_a_search_over_three_thousand_decisions_stays_quick(self):
        words = ["refresh", "token", "queue", "cache", "worker", "budget", "intake", "lookup", "rotate", "store"]
        operations.record(self.a, [sample_draft(title=f"Choice {n} on {words[n % 10]}",
                                                decision=f"Use the {words[n % 7]} for the {words[n % 3]}")
                                   for n in range(3000)])
        scope = Scope(own=(project_id(self.a),))
        with stores.opened() as store:
            started = time.perf_counter()
            for _ in range(5):
                rows = search.candidates(store.conn, scope, search.Filters(query="refresh token queue"))
            elapsed = (time.perf_counter() - started) / 5
        self.assertEqual(len(rows), search.TEXT_LIMIT)
        self.assertLess(elapsed, 0.5)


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
