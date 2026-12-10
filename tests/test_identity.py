"""The local-path identity rule (project-identity spec): the workspace folder and its kind, read from the files on
disk without running git."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dmem import identity, projects
from tests.support import HomeCase, needs_git, worktree


class LocateTests(HomeCase):
    def setUp(self):
        super().setUp()
        self.work = Path(tempfile.mkdtemp(prefix="dmem-identity-")).resolve()
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.work)], check=False)

    def settings(self, folder: Path) -> Path:
        (folder / ".dmem").mkdir(parents=True, exist_ok=True)
        (folder / ".dmem" / "config.toml").write_text("", encoding="utf-8")
        return folder

    def test_a_folder_without_git_or_settings_is_its_own_workspace(self):
        folder = self.work / "notes"
        folder.mkdir()
        place = projects.locate(folder)
        self.assertEqual((place.root, place.kind, place.set_up), (str(folder), "folder", False))

    def test_the_nearest_settings_above_make_the_workspace(self):
        top = self.settings(self.work / "top")
        inner = top / "a" / "b"
        inner.mkdir(parents=True)
        place = projects.locate(inner)
        self.assertEqual((place.root, place.set_up), (str(top), True))

    def test_a_checkout_top_folder_is_the_workspace_and_settings_above_it_do_not_count(self):
        self.settings(self.work)
        repo = needs_git(self, self.work / "repo")
        inner = repo / "src"
        inner.mkdir()
        place = projects.locate(inner)
        self.assertEqual((place.root, place.kind, place.set_up), (str(repo), "git", False))

    def test_a_worktree_names_its_main_checkout_and_branch(self):
        folder = worktree(self, self.work / "main", self.work / "wt", branch="feature-x")
        place = projects.locate(folder / ".")
        self.assertEqual((place.kind, place.main, place.branch), ("worktree", str(self.work / "main"), "feature-x"))

    def test_a_submodule_and_a_bare_repositorys_worktree(self):
        sub = self.work / "sub"
        sub.mkdir()
        (sub / ".git").write_text("gitdir: ../parent/.git/modules/sub\n", encoding="utf-8")
        self.assertEqual(projects.locate(sub).kind, "git")
        bare = self.work / "bare-wt"
        bare.mkdir()
        (bare / ".git").write_text("gitdir: ../repo.git/worktrees/bare-wt\n", encoding="utf-8")
        self.assertEqual(projects.locate(bare).kind, "bare-worktree")

    def test_the_data_home_is_never_a_workspace(self):
        with mock.patch.dict("os.environ", {"DMEM_HOME": str(self.work / ".dmem")}):
            self.settings(self.work)
            self.assertFalse(projects.locate(self.work).set_up)

    def test_git_is_never_run(self):
        repo = needs_git(self, self.work / "repo")
        with mock.patch("subprocess.run", side_effect=AssertionError("git was run")):
            projects.locate(repo)


class LookupTests(unittest.TestCase):
    def test_a_worktree_without_its_own_binding_uses_its_main_checkouts(self):
        place = identity.Place(root="/w/wt", kind="worktree", main="/w/main")
        self.assertEqual(identity.lookup(place, {"/w/main": "P-MAIN"}), "P-MAIN")
        self.assertEqual(identity.lookup(place, {"/w/main": "P-MAIN", "/w/wt": "P-WT"}), "P-WT")
        self.assertIsNone(identity.lookup(identity.Place(root="/w/x", kind="git"), {"/w/main": "P-MAIN"}))


class ThreadNameTests(unittest.TestCase):
    def test_draft_thread_then_feature_branch_then_general(self):
        place = identity.Place(root="/w", kind="git", branch="feature-x")
        self.assertEqual(projects.thread_name(place, "chosen"), "chosen")
        self.assertEqual(projects.thread_name(place, None), "feature-x")
        for branch in ("main", "master", None):
            self.assertEqual(projects.thread_name(identity.Place(root="/w", kind="git", branch=branch), None), "general")


if __name__ == "__main__":
    unittest.main()
