"""Binding workspaces to projects (project-identity spec): `dmem init` and `dmem project link`."""
import unittest

from dmem import binding, ledger, operations, registry, stores
from dmem.base import ToolError
from tests.support import StoreCase, project_id, sample_draft, worktree


class InitTests(StoreCase):
    def test_init_twice_changes_nothing(self):
        before = project_id(self.a)
        lines = binding.init(self.a)
        self.assertIn("Already set up", lines[0])
        self.assertEqual(project_id(self.a), before)

    def test_a_new_folder_gets_a_new_project_named_after_it(self):
        folder = self.home / "work" / "gamma"
        folder.mkdir()
        binding.init(folder)
        with stores.opened() as store:
            self.assertEqual(registry.project(store.conn, project_id(folder))["name"], "gamma")
        self.assertTrue((folder / ".dmem" / "config.toml").is_file())
        self.assertEqual((folder / ".dmem" / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_a_missing_gitignore_is_always_put_back(self):
        hand = self.home / "work" / "by-hand"
        (hand / ".dmem").mkdir(parents=True)
        (hand / ".dmem" / "config.toml").write_text("[referred-projects]\n", encoding="utf-8")
        (self.a / ".dmem" / ".gitignore").unlink()
        for folder in (hand, self.a):
            with self.subTest(folder=folder.name):
                binding.init(folder)
                self.assertEqual((folder / ".dmem" / ".gitignore").read_text(encoding="utf-8"), "*\n")
        self.assertEqual((hand / ".dmem" / "config.toml").read_text(encoding="utf-8"), "[referred-projects]\n")

    def test_deleted_settings_are_written_again_for_the_same_project(self):
        before = project_id(self.a)
        (self.a / ".dmem" / "config.toml").unlink()
        binding.init(self.a)
        self.assertEqual(project_id(self.a), before)

    def test_a_copied_folder_is_a_new_project(self):
        copy = self.home / "work" / "alpha-copy"
        copy.mkdir()
        (copy / ".dmem").mkdir()
        (copy / ".dmem" / "config.toml").write_text((self.a / ".dmem" / "config.toml").read_text(encoding="utf-8"),
                                                   encoding="utf-8")
        with self.assertRaisesRegex(ToolError, "not set up"):
            operations.record(copy, sample_draft())
        lines = binding.init(copy)
        self.assertIn("not bound to a project", lines[0])
        self.assertNotEqual(project_id(copy), project_id(self.a))

    def test_a_worktree_joins_its_main_checkouts_project_and_starts_with_its_referred_projects(self):
        main = self.home / "work" / "main"
        wt = worktree(self, main, self.home / "work" / "wt")
        binding.init(main)
        (main / ".dmem" / "config.toml").write_text(f'[referred-projects]\nbeta = "{self.b}"\n', encoding="utf-8")
        lines = binding.init(wt)
        self.assertIn("worktree", lines[0])
        self.assertEqual(project_id(wt), project_id(main))
        self.assertIn("beta", (wt / ".dmem" / "config.toml").read_text(encoding="utf-8"))

    def test_a_worktree_set_up_first_makes_and_binds_the_main_checkouts_project(self):
        main = self.home / "work" / "main"
        wt = worktree(self, main, self.home / "work" / "wt")
        binding.init(wt)
        with stores.opened() as store:
            self.assertEqual(registry.by_path(store.conn, str(main.resolve())), project_id(wt))

    def test_a_command_in_a_folder_that_is_not_set_up_changes_nothing(self):
        folder = self.home / "work" / "gamma"
        folder.mkdir()
        with self.assertRaisesRegex(ToolError, "dmem init"):
            operations.record(folder, sample_draft())
        with stores.opened() as store:
            self.assertEqual(len(registry.projects(store.conn)), 2)


class LinkTests(StoreCase):
    def test_a_moved_folder_takes_over_its_project(self):
        operations.record(self.a, sample_draft())
        moved = self.home / "work" / "alpha-moved"
        moved.mkdir()
        done = binding.link(moved, self.a)
        self.assertEqual(done["project"], "alpha")
        self.assertEqual(project_id(moved), project_id(self.a))
        self.assertTrue((moved / ".dmem" / "config.toml").is_file())

    def test_linking_a_moved_folder_releases_its_old_path(self):
        moved = self.a.parent / "alpha-moved"
        old = self.a.resolve()
        self.a.rename(moved)
        binding.link(moved, old)
        with stores.opened() as store:
            self.assertIsNone(registry.by_path(store.conn, str(old)))
        old.mkdir()
        binding.init(old)
        self.assertNotEqual(project_id(old), project_id(moved))

    def test_a_folder_that_is_another_project_with_decisions_is_refused(self):
        operations.record(self.b, sample_draft())
        with self.assertRaisesRegex(ToolError, "beta with 1 decision"):
            binding.link(self.b, self.a)
        with stores.opened() as store:
            self.assertEqual(ledger.counts(store.conn, ledger.Scope(own=(project_id(self.b),))), {project_id(self.b): 1})

    def test_an_unbound_folder_cannot_be_linked_to(self):
        stray = self.home / "work" / "stray"
        stray.mkdir()
        with self.assertRaisesRegex(ToolError, "not bound"):
            binding.link(self.a, stray)


if __name__ == "__main__":
    unittest.main()
