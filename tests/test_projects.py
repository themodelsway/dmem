import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from dmem import operations, projects, registry, stores
from tests.support import FakeGit, StoreCase, fake_repo, repos, sample_draft


class RemoteTests(unittest.TestCase):
    def test_forms_normalize_to_one(self):
        expected = "example.com/acme/alpha"
        for url in ("git@example.com:acme/alpha.git", "https://example.com/acme/alpha.git", "https://Example.com/acme/alpha/",
                    "https://user:secret@example.com/acme/alpha", "ssh://git@example.com:22/acme/alpha.git"):
            with self.subTest(url=url):
                self.assertEqual(projects.normalize_remote(url), expected)
        self.assertIsNone(projects.normalize_remote(None))


class ResolveTests(unittest.TestCase):
    def test_strong_identity(self):
        folder = Path(tempfile.mkdtemp())
        git = FakeGit(fake_repo(folder, ["R2", "R1"], "git@example.com:acme/x.git", branch="feature-x"))
        identity = projects.resolve(folder, git)
        self.assertEqual((identity.strength, identity.roots, identity.remote, identity.name),
                         ("strong", ["R1", "R2"], "example.com/acme/x", folder.name))
        self.assertEqual(projects.thread_name(identity, None), "feature-x")
        self.assertEqual(projects.thread_name(identity, "my thread"), "my thread")

    def test_default_branch_gives_general(self):
        folder = Path(tempfile.mkdtemp())
        identity = projects.resolve(folder, FakeGit(fake_repo(folder)))
        self.assertEqual(projects.thread_name(identity, None), "general")

    def test_plain_folder_and_no_commits_and_shallow_are_weak(self):
        folder = Path(tempfile.mkdtemp())
        self.assertEqual(projects.resolve(folder, FakeGit({})).strength, "weak")
        no_commits = fake_repo(folder)
        no_commits.pop((str(folder.resolve()), ("rev-list", "--max-parents=0", "HEAD")))
        self.assertEqual(projects.resolve(folder, FakeGit(no_commits)).strength, "weak")
        self.assertEqual(projects.resolve(folder, FakeGit(fake_repo(folder, shallow=True))).strength, "weak")


class MatchTests(StoreCase):
    def project_of(self, folder, git):
        registry_store, commons_store = stores.open_shared()
        try:
            return operations.find_project(registry_store, projects.resolve(folder, git))
        finally:
            registry_store.close()
            commons_store.close()

    def listing(self):
        store = stores.open_store(operations.base.registry_path(), "registry")
        try:
            return {p["id"]: (p, registry.paths(store.conn, p["id"])) for p in registry.projects(store.conn)}
        finally:
            store.close()

    def test_clone_and_worktree_join_the_project_with_a_new_path(self):
        clone, worktree = self.home / "clone", self.home / "wt"
        clone.mkdir(), worktree.mkdir()
        git = repos(fake_repo(self.a, ["R"], "git@example.com:acme/alpha.git"),
                    fake_repo(clone, ["R"], "https://example.com/acme/alpha"),
                    fake_repo(worktree, ["R"], "git@example.com:acme/alpha.git", branch="wt-branch"))
        for folder in (self.a, clone, worktree):
            operations.record(folder, sample_draft(), git)
        (project,) = self.listing().values()
        self.assertEqual(len(project[1]), 3)
        self.assertTrue(project[1][0]["current"])

    def test_fork_is_another_project(self):
        fork = self.home / "fork"
        fork.mkdir()
        git = repos(fake_repo(self.a, ["R"], "git@example.com:acme/alpha.git"),
                    fake_repo(fork, ["R"], "git@example.com:someone/alpha.git"))
        operations.record(self.a, sample_draft(), git)
        operations.record(fork, sample_draft(), git)
        self.assertEqual(len(self.listing()), 2)

    def test_remote_added_later_keeps_the_project(self):
        operations.record(self.a, sample_draft(), FakeGit(fake_repo(self.a, ["R"])))
        operations.record(self.a, sample_draft(), FakeGit(fake_repo(self.a, ["R"], "git@example.com:acme/alpha.git")))
        (project,) = self.listing().values()
        self.assertEqual(project[0]["remote"], "example.com/acme/alpha")

    def test_checkout_without_origin_of_a_repository_and_its_fork_is_refused(self):
        fork, bare = self.home / "fork", self.home / "no-origin"
        fork.mkdir(), bare.mkdir()
        git = repos(fake_repo(self.a, ["R"], "git@example.com:acme/alpha.git"),
                    fake_repo(fork, ["R"], "git@example.com:someone/alpha.git"), fake_repo(bare, ["R"]))
        operations.record(self.a, sample_draft(), git)
        operations.record(fork, sample_draft(), git)
        with self.assertRaisesRegex(operations.ToolError, "several projects.*git remote add origin"):
            operations.record(bare, sample_draft(), git)
        with self.assertRaisesRegex(operations.ToolError, "several projects"):
            self.project_of(bare, git)
        self.assertEqual(len(self.listing()), 2)

    def test_folder_already_seen_keeps_its_project_when_the_history_is_shared(self):
        upstream, fork = self.home / "upstream", self.home / "fork"
        upstream.mkdir(), fork.mkdir()
        local = FakeGit(fake_repo(self.a, ["R"]))
        operations.record(self.a, sample_draft(), local)
        git = repos(fake_repo(self.a, ["R"]), fake_repo(upstream, ["R"], "git@example.com:acme/alpha.git"),
                    fake_repo(fork, ["R"], "git@example.com:someone/alpha.git"))
        operations.record(upstream, sample_draft(), git)
        operations.record(fork, sample_draft(), git)
        first = self.project_of(upstream, git)
        self.assertEqual(self.project_of(self.a, git), first)
        self.assertNotEqual(self.project_of(fork, git), first)

    def test_shallow_clone_with_known_origin(self):
        shallow = self.home / "shallow"
        shallow.mkdir()
        git = repos(fake_repo(self.a, ["R"], "git@example.com:acme/alpha.git"),
                    fake_repo(shallow, ["GRAFT"], "https://example.com/acme/alpha", shallow=True))
        operations.record(self.a, sample_draft(), git)
        self.assertIsNotNone(self.project_of(shallow, git))

    def test_plain_folder_is_a_weak_project(self):
        operations.record(self.a, sample_draft(), FakeGit({}))
        (project,) = self.listing().values()
        self.assertEqual(project[0]["strength"], "weak")


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class RealGitTests(StoreCase):
    def shell_git(self, *args, cwd):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                       env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
                            "GIT_COMMITTER_EMAIL": "t@example.com", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
                            "HOME": str(self.home)})

    def test_repository_and_its_worktree_are_one_project(self):
        repo = self.home / "real"
        repo.mkdir()
        self.shell_git("init", "-q", "-b", "main", cwd=repo)
        self.shell_git("commit", "-q", "--allow-empty", "-m", "first", cwd=repo)
        self.shell_git("worktree", "add", "-q", "-b", "side", str(self.home / "real-wt"), cwd=repo)
        main_identity = projects.resolve(repo)
        wt_identity = projects.resolve(self.home / "real-wt")
        self.assertEqual((main_identity.strength, main_identity.roots), ("strong", wt_identity.roots))
        operations.record(repo, sample_draft())
        operations.record(self.home / "real-wt", sample_draft())
        self.assertEqual(len(stores.project_ids_on_disk()), 1)


if __name__ == "__main__":
    unittest.main()
