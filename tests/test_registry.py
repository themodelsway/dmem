import unittest

from dmem import events, operations, registry, stores
from tests.support import StoreCase, sample_draft


class RegistryTests(StoreCase):
    def test_registry_tables_hold_no_decision_content(self):
        operations.record(self.a, sample_draft(title="Secret pricing rule", why="Client X pays per seat."))
        with stores.opened() as store:
            rows = [tuple(r) for table in ("projects", "folders") for r in store.conn.execute(f"SELECT * FROM {table}")]
            names = sorted(p["name"] for p in registry.projects(store.conn))
        self.assertNotIn("Secret pricing", repr(rows))
        self.assertEqual(names, ["alpha", "beta"])

    def test_a_folder_is_bound_to_one_project_and_the_later_binding_wins(self):
        with stores.opened() as store, store.transaction() as conn:
            for project in ("P-FIRST", "P-SECOND"):
                events.append(conn, "project.created", project, None, {"name": project}, stores.apply)
                events.append(conn, "folder.bound", project, None, {"path": "/work/shared-folder"}, stores.apply)
            self.assertEqual(registry.by_path(conn, "/work/shared-folder"), "P-SECOND")
            self.assertEqual(registry.folders(conn, "P-FIRST"), [])


if __name__ == "__main__":
    unittest.main()
