"""The local-path identity rule (project-identity spec): the workspace folder and its kind, read from the files on
disk without running git."""
import os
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

    def test_outside_git_the_folder_itself_is_the_workspace(self):
        top = self.settings(self.work / "top")
        inner = top / "a" / "b"
        inner.mkdir(parents=True)
        place = projects.locate(inner)
        self.assertEqual((place.root, place.set_up), (str(inner), False))

    def test_inside_git_the_nearest_settings_below_the_top_make_the_workspace(self):
        top = needs_git(self, self.work / "top")
        package = self.settings(top / "packages" / "one")
        inner = package / "src"
        inner.mkdir(parents=True)
        self.assertEqual(projects.locate(inner).root, str(package))
        other = top / "docs"
        other.mkdir()
        self.assertEqual(projects.locate(other).root, str(top))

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
        git_dir = self.work / "repo.git" / "worktrees" / "bare-wt"
        git_dir.mkdir(parents=True)
        (self.work / "repo.git" / "config").write_text("[core]\n\tbare = true\n", encoding="utf-8")
        (git_dir / "commondir").write_text("../..\n", encoding="utf-8")
        (git_dir / "gitdir").write_text(f"{bare / '.git'}\n", encoding="utf-8")
        (bare / ".git").write_text("gitdir: ../repo.git/worktrees/bare-wt\n", encoding="utf-8")
        self.assertEqual(projects.locate(bare).kind, "bare-worktree")

    def test_a_copied_worktree_pointer_proves_nothing(self):
        folder = worktree(self, self.work / "main", self.work / "wt")
        copy = self.work / "copy"
        copy.mkdir()
        (copy / ".git").write_text((folder / ".git").read_text(encoding="utf-8"), encoding="utf-8")
        place = projects.locate(copy)
        self.assertEqual((place.kind, place.main), ("git", None))
        self.assertIsNone(identity.lookup(place, {str(self.work / "main"): "P-MAIN"}, self.home))

    def test_a_worktree_of_a_checkout_with_its_git_folder_elsewhere_finds_it_among_the_bound_folders(self):
        main = self.work / "main"
        needs_git(self, self.work / "probe")
        subprocess.run(["git", "init", "-q", "--separate-git-dir", str(self.work / "outside.git"), str(main)],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit",
                        "-q", "--allow-empty", "-m", "first"], check=True, capture_output=True)
        wt = self.work / "wt"
        subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "-b", "feature-x", str(wt)], check=True,
                       capture_output=True)
        place = projects.locate(wt)
        self.assertEqual((place.kind, place.main), ("worktree", None))
        self.settings(main)
        self.assertEqual(identity.lookup(place, {str(main): "P-MAIN"}, self.home), "P-MAIN")

    def test_the_data_home_is_never_a_workspace(self):
        with mock.patch.dict("os.environ", {"DMEM_HOME": str(self.work / ".dmem")}):
            self.settings(self.work)
            self.assertFalse(projects.locate(self.work).set_up)

    def test_git_is_never_run(self):
        repo = needs_git(self, self.work / "repo")
        with mock.patch("subprocess.run", side_effect=AssertionError("git was run")):
            projects.locate(repo)


class LookupTests(HomeCase):
    def setUp(self):
        super().setUp()
        self.work = Path(tempfile.mkdtemp(prefix="dmem-lookup-")).resolve()
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.work)], check=False)
        for name in ("main", "wt", "x"):
            (self.work / name / ".dmem").mkdir(parents=True)
            (self.work / name / ".dmem" / "config.toml").write_text("", encoding="utf-8")

    def place(self, name: str, **fields) -> identity.Place:
        return identity.Place(root=str(self.work / name), set_up=identity.is_workspace(self.work / name, self.home),
                              **fields)

    def test_a_worktree_without_its_own_binding_uses_its_main_checkouts(self):
        main = str(self.work / "main")
        place = self.place("wt", kind="worktree", main=main)
        self.assertEqual(identity.lookup(place, {main: "P-MAIN"}, self.home), "P-MAIN")
        self.assertEqual(identity.lookup(place, {main: "P-MAIN", place.root: "P-WT"}, self.home), "P-WT")
        self.assertIsNone(identity.lookup(self.place("x", kind="git"), {main: "P-MAIN"}, self.home))

    def test_a_bound_folder_counts_only_while_its_settings_can_be_read(self):
        place = self.place("x", kind="folder")
        bound = {place.root: "P-X"}
        self.assertEqual(identity.lookup(place, bound, self.home), "P-X")
        (self.work / "x" / ".dmem" / "config.toml").unlink()            # replaced, or settings removed
        self.assertIsNone(identity.lookup(self.place("x", kind="folder"), bound, self.home))

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "needs Unix file modes and a non-root user")
    def test_settings_the_session_cannot_open_count_as_denied(self):
        path = self.work / "x" / ".dmem" / "config.toml"
        path.chmod(0)
        self.addCleanup(path.chmod, 0o600)
        self.assertEqual(identity.settings_state(self.work / "x"), identity.DENIED)
        self.assertIsNone(identity.lookup(self.place("x", kind="folder"), {str(self.work / "x"): "P-X"}, self.home))

    def test_a_worktree_falls_back_only_to_a_main_checkout_with_readable_settings(self):
        main = str(self.work / "main")
        (self.work / "main" / ".dmem" / "config.toml").unlink()
        place = identity.Place(root=str(self.work / "other"), kind="worktree", main=main)
        self.assertIsNone(identity.lookup(place, {main: "P-MAIN"}, self.home))


class ThreadNameTests(unittest.TestCase):
    def test_draft_thread_then_feature_branch_then_general(self):
        place = identity.Place(root="/w", kind="git", branch="feature-x")
        self.assertEqual(projects.thread_name(place, "chosen"), "chosen")
        self.assertEqual(projects.thread_name(place, None), "feature-x")
        for branch in ("main", "master", None):
            self.assertEqual(projects.thread_name(identity.Place(root="/w", kind="git", branch=branch), None), "general")


if __name__ == "__main__":
    unittest.main()
