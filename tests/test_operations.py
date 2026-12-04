import unittest

from dmem import base, operations, project_store, stores
from dmem.base import ToolError
from tests.store.support import project_store as open_project
from tests.support import StoreCase, fixed_time, opened_files, sample_draft


class OperationsCase(StoreCase):
    def record(self, folder=None, **changes):
        return operations.record(folder or self.a, sample_draft(**changes), self.git)[0]["id"]

    def project_id(self, folder):
        store = open_project(folder, self.git)
        try:
            return store.path.parent.name
        finally:
            store.close()

    def row(self, decision_id, folder=None):
        store = open_project(folder or self.a, self.git)
        try:
            return project_store.decision(store.conn, decision_id), project_store.links_of(store.conn, decision_id)
        finally:
            store.close()


class LinkTests(OperationsCase):
    def test_supersede_after_recording(self):
        with fixed_time("2026-03-02T09:00:00+00:00"):
            old = self.record(decided_at="2026-03-02")
            new = self.record(title="Later choice", decided_at="2026-11-27")
        row, changed = operations.link(self.a, new, "supersedes", old, self.git)
        self.assertTrue(changed)
        self.assertEqual(row["id"], new)
        old_row, old_links = self.row(old)
        assert old_row is not None
        self.assertEqual((old_row["status"], old_row["valid_until"]), ("superseded", "2026-11-27T00:00:00+00:00"))
        self.assertEqual(old_links, {"superseded_by": [new]})
        self.assertEqual(self.row(new)[1], {"supersedes": [old]})

    def test_link_into_another_project_is_refused(self):
        mine, theirs = self.record(), self.record(self.b)
        with self.assertRaisesRegex(ToolError, "stay within one project"):
            operations.link(self.a, mine, "depends_on", theirs, self.git)

    def test_link_to_itself_is_refused(self):
        mine = self.record()
        with self.assertRaisesRegex(ToolError, "cannot link to itself"):
            operations.link(self.a, mine, "depends_on", mine, self.git)

    def test_retracted_target_is_refused(self):
        first, second = self.record(), self.record(title="Second")
        operations.retract(self.a, first, self.git)
        with self.assertRaisesRegex(ToolError, "retracted"):
            operations.link(self.a, second, "reaffirms", first, self.git)

    def test_unknown_kind_is_refused(self):
        first, second = self.record(), self.record(title="Second")
        with self.assertRaisesRegex(ToolError, "supersedes, depends_on, reaffirms"):
            operations.link(self.a, second, "conflicts", first, self.git)

    def test_repeated_link_changes_nothing(self):
        first, second = self.record(), self.record(title="Second")
        operations.link(self.a, second, "depends_on", first, self.git)
        store = open_project(self.a, self.git)
        before = stores.canonical_dump(store)
        store.close()
        _, changed = operations.link(self.a, second, "depends_on", first, self.git)
        self.assertFalse(changed)
        store = open_project(self.a, self.git)
        try:
            self.assertEqual(stores.canonical_dump(store), before)
        finally:
            store.close()

    def test_rebuild_after_a_later_supersede_is_identical(self):
        first, second = self.record(), self.record(title="Second")
        operations.link(self.a, second, "supersedes", first, self.git)
        store = open_project(self.a, self.git)
        try:
            before = stores.canonical_dump(store)
            with store.transaction():
                stores.rebuild_derived(store)
            self.assertEqual(stores.canonical_dump(store), before)
        finally:
            store.close()

    def test_shared_target_shows_as_superseded_in_the_commons(self):
        first, second = self.record(), self.record(title="Second")
        operations.link(self.a, second, "supersedes", first, self.git)
        registry_store, commons_store = stores.open_shared()
        try:
            status = commons_store.conn.execute("SELECT status FROM entries WHERE id = ?", (first,)).fetchone()[0]
            links = commons_store.conn.execute("SELECT kind, to_id FROM entry_links WHERE from_id = ?", (second,)).fetchall()
        finally:
            registry_store.close()
            commons_store.close()
        self.assertEqual(status, "superseded")
        self.assertEqual([tuple(r) for r in links], [("supersedes", first)])


class WriteByProjectTests(OperationsCase):
    def test_edit_by_folder_and_by_project_id_agree(self):
        by_folder, by_id = self.record(), self.record(title="Twin")
        operations.edit(self.a, by_folder, "why", "A clearer reason.", self.git)
        operations.edit(self.project_id(self.a), by_id, "why", "A clearer reason.")
        first, second = self.row(by_folder)[0], self.row(by_id)[0]
        assert first is not None and second is not None
        self.assertEqual(first["why"], second["why"])

    def test_write_by_project_id_opens_only_that_project(self):
        decision_id = self.record()
        self.record(self.b)
        project_a = self.project_id(self.a)
        with opened_files() as seen:
            operations.deprecate(project_a, decision_id, "no longer used", None)
        touched = {s for s in seen if s.endswith(".sqlite")}
        self.assertEqual(touched, {str(base.registry_path()), str(base.commons_path()),
                                   str(base.project_store_path(project_a))})

    def test_unknown_project_id(self):
        with self.assertRaisesRegex(ToolError, "No project with id P-NOPE"):
            operations.retract("P-NOPE", "7F3K")


class VersionTests(OperationsCase):
    def test_change_made_elsewhere_is_refused(self):
        decision_id = self.record()
        store = open_project(self.a, self.git)
        seen = project_store.version(store.conn, decision_id)
        store.close()
        operations.edit(self.a, decision_id, "why", "Changed from the command line.", self.git)
        with self.assertRaises(operations.Conflict):
            operations.edit(self.project_id(self.a), decision_id, "why", "Changed on the page.", version=seen)
        row = self.row(decision_id)[0]
        assert row is not None
        self.assertEqual(row["why"], "Changed from the command line.")

    def test_current_version_is_accepted(self):
        decision_id = self.record()
        store = open_project(self.a, self.git)
        seen = project_store.version(store.conn, decision_id)
        store.close()
        row = operations.edit(self.project_id(self.a), decision_id, "why", "Changed on the page.", version=seen)
        self.assertEqual(row["why"], "Changed on the page.")


if __name__ == "__main__":
    unittest.main()
