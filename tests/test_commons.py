import unittest
import unittest.mock

from dmem import base, commons, operations, stores
from tests.store.support import project_store as open_project
from tests.support import StoreCase, fake_repo, repos, sample_draft


def commons_rows():
    store = stores.open_store(base.commons_path(), "commons")
    try:
        return [dict(r) for r in store.conn.execute("SELECT * FROM entries")]
    finally:
        store.close()


def commons_bytes():
    return b"".join(p.read_bytes() for p in base.commons_path().parent.glob("store.sqlite*"))


class ProjectionTests(StoreCase):
    def test_tech_decision_is_projected_without_thread_source_or_actors(self):
        feature = self.home / "alpha"
        feature.mkdir()
        git = repos(fake_repo(feature, ["R"], branch="acme-pricing-page"))
        operations.record(feature, sample_draft(source={"kind": "claude-transcript", "ref": "session-42/msg-9"},
                                                actors=[{"kind": "agent", "name": "claude-code", "model": "m-1"}]), git)
        (row,) = commons_rows()
        self.assertEqual(row["title"], "Option A for sync")
        raw = commons_bytes()
        for text in (b"acme-pricing-page", b"session-42", b"claude-code", b"m-1"):
            self.assertNotIn(text, raw)

    def test_project_decision_is_never_projected(self):
        operations.record(self.a, sample_draft(scope="project", title="Free tier allows 3 runs"), self.git)
        self.assertEqual(commons_rows(), [])
        self.assertNotIn(b"Free tier", commons_bytes())

    def test_crash_after_commit_is_caught_up_by_the_next_command(self):
        with unittest.mock.patch.object(operations, "_project_changes", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                operations.record(self.a, sample_draft(title="Committed before the crash"), self.git)
        self.assertEqual(commons_rows(), [])
        operations.record(self.a, sample_draft(scope="project", title="Next command"), self.git)
        self.assertEqual([r["title"] for r in commons_rows()], ["Committed before the crash"])

    def test_deleted_commons_is_restored_by_rebuild_all_or_the_next_command(self):
        operations.record(self.a, sample_draft(), self.git)
        operations.record(self.b, sample_draft(title="Beta choice"), self.git)
        before = sorted(r["id"] for r in commons_rows())
        for path in base.commons_path().parent.glob("store.sqlite*"):
            path.unlink()
        operations.rebuild_all()
        self.assertEqual(sorted(r["id"] for r in commons_rows()), before)

    def test_scope_edit_and_retract_remove_the_entry(self):
        (first,) = operations.record(self.a, sample_draft(), self.git)
        (second,) = operations.record(self.a, sample_draft(title="Second"), self.git)
        operations.edit(self.a, first["id"], "scope", "project", self.git)
        operations.retract(self.a, second["id"], self.git)
        self.assertEqual(commons_rows(), [])
        operations.edit(self.a, first["id"], "scope", "tech", self.git)
        self.assertEqual([r["id"] for r in commons_rows()], [first["id"]])


class SharingTests(StoreCase):
    def test_sharing_none_removes_and_tech_restores(self):
        operations.record(self.a, sample_draft(), self.git)
        operations.record(self.b, sample_draft(title="Beta"), self.git)
        store = open_project(self.a, self.git)
        before = stores.canonical_dump(store)
        store.close()
        operations.set_sharing("alpha", "none")
        self.assertEqual([r["project_name"] for r in commons_rows()], ["beta"])
        store = open_project(self.a, self.git)
        self.assertEqual(stores.canonical_dump(store), before)
        store.close()
        operations.record(self.a, sample_draft(title="While private"), self.git)
        self.assertEqual([r["project_name"] for r in commons_rows()], ["beta"])
        operations.set_sharing("alpha", "tech")
        self.assertEqual(sorted(r["project_name"] for r in commons_rows()), ["alpha", "alpha", "beta"])

    def test_unknown_value(self):
        with self.assertRaisesRegex(operations.ToolError, "tech, none"):
            operations.set_sharing("alpha", "team")


class HelperTests(unittest.TestCase):
    def test_shared_problem_id_is_stable_per_normalized_statement(self):
        self.assertEqual(commons.shared_problem_id("How to  Sync?"), commons.shared_problem_id("how to sync?"))
        self.assertNotEqual(commons.shared_problem_id("a"), commons.shared_problem_id("b"))


if __name__ == "__main__":
    unittest.main()
