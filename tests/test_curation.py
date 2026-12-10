"""curation spec: prune, moved folders and topic merge (`dmem/curation.py`)."""
import shutil
import sqlite3
import subprocess
import unittest
from unittest import mock

from dmem import base, curation, stores
from tests.cli.support import CliCase
from tests.hooks.support import run_hook
from tests.support import git_checkout, refer

PHRASE = "zebra-crossing-phrase"


class PruneTests(CliCase):
    def project_events(self, folder):
        project_id = self.json_of("recall", "--cwd", folder)["project"]["id"]
        with sqlite3.connect(base.project_store_path(project_id)) as conn:
            return [(r[0], r[1]) for r in conn.execute("SELECT type, data FROM events ORDER BY seq")]

    def test_needs_a_selection(self):
        self.record(self.a)
        code, _, err = self.dmem("prune", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("Name decisions to prune", err)

    def test_dry_run_changes_nothing(self):
        for n in range(2):
            gone = self.record(self.a, title=f"Wrong {n}")
            self.dmem("retract", gone["short"], "--cwd", self.a)
        self.record(self.a, title="Kept")
        out = self.json_of("prune", "--status", "retracted", "--cwd", self.a)
        self.assertEqual((len(out["items"]), out["applied"]), (2, False))
        self.assertIn("Dry run", out["note"])
        self.assertEqual(len(self.json_of("recall", "--status", "any", "--cwd", self.a)["items"]), 3)

    def test_pruned_for_good(self):
        refer(self.b, self.a)
        gone = self.record(self.a, title="Holds a phrase", why=f"Because of {PHRASE}.")
        self.record(self.a, title="Kept")
        self.json_of("recall", "--cwd", self.b)
        out = self.json_of("prune", gone["short"], "--apply", "--cwd", self.a)
        self.assertTrue(out["applied"])
        self.assertIn("still holds them", out["note"])
        self.assertEqual(self.dmem("show", gone["id"], "--cwd", self.a)[0], 1)
        logged = self.project_events(self.a)
        self.assertNotIn(PHRASE, "".join(d for _, d in logged))
        self.assertEqual(logged[-1][0], "store.pruned")
        with sqlite3.connect(base.commons_path()) as conn:
            self.assertNotIn(PHRASE, " ".join(str(r) for r in conn.execute("SELECT * FROM entries")))
        self.assertEqual([i["title"] for i in self.json_of("recall", "--cwd", self.a)["items"]], ["Kept"])
        self.assertEqual([i["title"] for i in self.json_of("recall", "--cwd", self.b, "--topic", "area-a")["items"]],
                         ["Kept"])

    def test_rebuild_gives_the_same_state(self):
        gone = self.record(self.a, title="Old")
        self.record(self.a, title="Kept")
        self.json_of("prune", gone["short"], "--apply", "--cwd", self.a)
        project_id = self.json_of("recall", "--cwd", self.a)["project"]["id"]
        store = stores.open_store(base.project_store_path(project_id), "project")
        try:
            before = stores.canonical_dump(store)
            with store.transaction(write=True):
                stores.rebuild_derived(store)
            self.assertEqual(stores.canonical_dump(store), before)
        finally:
            store.close()

    def test_kept_decision_loses_its_link_to_a_pruned_one(self):
        old = self.record(self.a, title="Old")
        new = self.record(self.a, title="New", links=[{"kind": "supersedes", "to": old["id"]}])
        self.json_of("prune", old["short"], "--apply", "--cwd", self.a)
        card = self.json_of("show", new["id"], "--cwd", self.a)["items"][0]
        self.assertEqual((card["status"], card["links"]), ("accepted", {}))

    def test_newer_decision_alone_is_refused(self):
        old = self.record(self.a, title="Old")
        new = self.record(self.a, title="New", links=[{"kind": "supersedes", "to": old["id"]}])
        code, _, err = self.dmem("prune", new["short"], "--apply", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("Prune both or neither", err)
        self.assertEqual(self.json_of("show", old["id"], "--cwd", self.a)["items"][0]["status"], "superseded")

    def test_filters_before_and_unreviewed(self):
        self.record(self.a, title="Old", decided_at="2025-03-01")
        self.record(self.a, title="New", decided_at="2026-03-01")
        out = self.json_of("prune", "--before", "2026-01", "--cwd", self.a)
        self.assertEqual([i["title"] for i in out["items"]], ["Old"])
        self.assertEqual(self.json_of("prune", "--unreviewed-only", "--cwd", self.a)["items"], [])


class PruneSafetyTests(CliCase):
    def retracted(self, title):
        item = self.record(self.a, title=title)
        self.dmem("retract", item["short"], "--cwd", self.a)
        return item

    def test_apply_needs_the_approved_ids(self):
        self.retracted("Wrong")
        code, _, err = self.dmem("prune", "--status", "retracted", "--apply", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("give their ids from the dry run", err)
        self.assertEqual(len(self.json_of("prune", "--status", "retracted", "--cwd", self.a)["items"]), 1)

    def test_a_decision_retracted_after_the_dry_run_is_kept(self):
        first = self.retracted("First wrong")
        previewed = [i["id"] for i in self.json_of("prune", "--status", "retracted", "--cwd", self.a)["items"]]
        second = self.retracted("Second wrong")
        out = self.json_of("prune", *previewed, "--status", "retracted", "--apply", "--cwd", self.a)
        self.assertEqual([i["id"] for i in out["items"]], [first["id"]])
        self.assertEqual(self.json_of("show", second["id"], "--cwd", self.a)["items"][0]["status"], "retracted")

    def test_an_approved_id_that_no_longer_matches_is_refused(self):
        item = self.record(self.a, title="Was retracted")
        self.dmem("retract", item["short"], "--cwd", self.a)
        self.json_of("prune", "--status", "retracted", "--cwd", self.a)
        code, _, err = self.dmem("prune", item["id"], "--status", "accepted", "--apply", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("no longer match", err)
        self.assertEqual(self.json_of("show", item["id"], "--cwd", self.a)["items"][0]["status"], "retracted")

    def test_a_write_committed_while_the_prune_runs_is_kept(self):
        gone = self.retracted("Wrong")
        real_backup = curation.backup.backup

        def backup_then_write(label=""):
            taken = real_backup(label)
            self.record(self.a, title="Written meanwhile")
            return taken

        with mock.patch.object(curation.backup, "backup", backup_then_write):
            self.json_of("prune", gone["id"], "--apply", "--cwd", self.a)
        titles = [i["title"] for i in self.json_of("recall", "--cwd", self.a)["items"]]
        self.assertIn("Written meanwhile", titles)
        self.assertEqual(self.dmem("show", gone["id"], "--cwd", self.a)[0], 1)

    def test_no_temporary_store_is_left(self):
        gone = self.retracted("Wrong")
        self.json_of("prune", gone["id"], "--apply", "--cwd", self.a)
        self.assertEqual(list(base.projects_dir().glob("*/prune*")), [])

    def test_the_log_is_append_only_again_afterwards(self):
        gone = self.retracted("Wrong")
        self.json_of("prune", gone["id"], "--apply", "--cwd", self.a)
        project_id = self.json_of("recall", "--cwd", self.a)["project"]["id"]
        with sqlite3.connect(base.project_store_path(project_id)) as conn, self.assertRaises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM events")


class MovedFolderTests(CliCase):
    def setUp(self):
        super().setUp()
        if shutil.which("git") is None:
            self.skipTest("git is not installed")

    def test_refresh_finds_a_moved_checkout(self):
        repo = git_checkout(self.home / "work" / "gamma")
        self.record(repo)
        moved = self.home / "work" / "gamma-moved"
        repo.rename(moved)
        out = self.json_of("project", "refresh", "--roots", self.home / "work")
        status = {i["project"]: i["status"] for i in out["items"]}
        self.assertEqual(status["gamma"], "moved")
        self.assertEqual(self.json_of("recall", "--cwd", moved)["project"]["name"], "gamma")

    def test_missing_project_is_reported_and_kept(self):
        repo = git_checkout(self.home / "work" / "delta")
        self.record(repo)
        shutil.rmtree(repo)
        out = self.json_of("project", "refresh", "--roots", self.home / "work")
        self.assertEqual({i["project"]: i["status"] for i in out["items"]}["delta"], "missing")

    def test_link_refuses_another_projects_folder(self):
        self.record(self.a)
        self.record(self.b)
        code, _, err = self.dmem("project", "link", self.b, "--to", "alpha")
        self.assertEqual(code, 1)
        self.assertIn("belongs to project beta", err)

    def test_link_adds_a_folder(self):
        self.record(self.a)
        other = self.home / "work" / "alpha-copy"
        other.mkdir()
        self.json_of("project", "link", other, "--to", "alpha")
        self.assertEqual(self.json_of("recall", "--cwd", other)["project"]["name"], "alpha")

    def test_refresh_never_takes_a_fork_for_the_moved_checkout(self):
        repo = git_checkout(self.home / "work" / "zeta", origin="https://example.invalid/team/zeta.git")
        self.record(repo)
        fork = self.home / "work" / "zeta-fork"
        subprocess.run(["git", "clone", "-q", str(repo), str(fork)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(fork), "remote", "set-url", "origin", "https://example.invalid/me/zeta.git"],
                       check=True, capture_output=True)
        repo.rename(self.home / "zeta-far-away")
        out = self.json_of("project", "refresh", "--roots", self.home / "work")
        self.assertEqual({i["project"]: i["status"] for i in out["items"]}["zeta"], "missing")

    def test_link_refuses_a_plain_folder_for_a_git_project(self):
        repo = git_checkout(self.home / "work" / "eta")
        self.record(repo)
        plain = self.home / "work" / "eta-notes"
        plain.mkdir()
        code, _, err = self.dmem("project", "link", plain, "--to", "eta")
        self.assertEqual(code, 1)
        self.assertIn("is not a checkout of project eta", err)

    def test_link_refuses_a_fork_of_the_project(self):
        repo = git_checkout(self.home / "work" / "theta", origin="https://example.invalid/team/theta.git")
        self.record(repo)
        fork = self.home / "work" / "theta-fork"
        subprocess.run(["git", "clone", "-q", str(repo), str(fork)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(fork), "remote", "set-url", "origin", "https://example.invalid/me/theta.git"],
                       check=True, capture_output=True)
        self.assertEqual(self.dmem("project", "link", fork, "--to", "theta")[0], 1)

    def test_hook_recognises_a_new_checkout_of_a_known_repository(self):
        repo = git_checkout(self.home / "work" / "epsilon")
        self.record(repo)
        clone = self.home / "elsewhere" / "epsilon-clone"
        subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True, capture_output=True)
        lines = run_hook("session-start", {"cwd": str(clone)}, self.home).stdout.splitlines()
        self.assertEqual(lines[0], "Decision memory for epsilon: 1 decision. Most recent:")


class TopicMergeTests(CliCase):
    def test_merge_a_near_duplicate(self):
        first = self.record(self.a, topics=["logs"])
        second = self.record(self.a, topics=["logs/format", "area-a"])
        self.record(self.a, topics=["logging"])
        out = self.json_of("topics", "merge", "logs", "logging", "--cwd", self.a)
        self.assertEqual(sorted(out["changed"]), sorted([first["id"], second["id"]]))
        keys = [t["topic"] for t in self.json_of("topics", "--cwd", self.a)["topics"]]
        self.assertEqual(keys, ["area-a", "logging", "logging/format"])
        history = self.json_of("show", second["id"], "--history", "--cwd", self.a)["items"][0]["history"]
        self.assertEqual(history[-1]["field"], "topics")


class RenameTests(unittest.TestCase):
    def test_renamed_keeps_order_and_drops_repeats(self):
        self.assertEqual(curation.renamed(["logs", "logging", "logs/x"], "logs", "logging"), ["logging", "logging/x"])
        self.assertEqual(curation.renamed(["logsy"], "logs", "logging"), ["logsy"])
