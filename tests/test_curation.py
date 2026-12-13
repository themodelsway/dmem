"""curation spec: prune and topic merge (`dmem/curation.py`)."""
import sqlite3
from contextlib import closing
import unittest
from unittest import mock

from dmem import base, curation, stores
from tests.cli.support import CliCase
from tests.support import refer

PHRASE = "zebra-crossing-phrase"


class PruneTests(CliCase):
    def project_events(self, folder):
        project_id = self.json_of("recall", "--cwd", folder)["project"]["id"]
        with closing(sqlite3.connect(base.db_path())) as conn, conn:
            return [(r[0], r[1]) for r in conn.execute("SELECT type, data FROM events WHERE project_id = ? ORDER BY seq",
                                                      (project_id,))]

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
        self.assertIn("holds a copy", out["note"])
        self.assertEqual(self.dmem("show", gone["id"], "--cwd", self.a)[0], 1)
        logged = self.project_events(self.a)
        self.assertNotIn(PHRASE, "".join(d for _, d in logged))
        self.assertEqual(logged[-1][0], "store.pruned")
        with closing(sqlite3.connect(base.db_path())) as conn, conn:
            self.assertNotIn(PHRASE, " ".join(str(r) for r in conn.execute("SELECT * FROM decisions")))
        self.assertEqual([i["title"] for i in self.json_of("recall", "--cwd", self.a)["items"]], ["Kept"])
        self.assertEqual([i["title"] for i in self.json_of("recall", "--cwd", self.b, "--topic", "area-a")["items"]],
                         ["Kept"])

    def test_rebuild_gives_the_same_state(self):
        gone = self.record(self.a, title="Old")
        self.record(self.a, title="Kept")
        self.json_of("prune", gone["short"], "--apply", "--cwd", self.a)
        store = stores.open_store(base.db_path())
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
    def retracted(self, title, **fields):
        item = self.record(self.a, title=title, **fields)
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

    def test_the_pruned_text_is_not_left_in_the_file(self):
        gone = self.retracted("Wrong", why=f"Because of {PHRASE}.")
        self.json_of("prune", gone["id"], "--apply", "--cwd", self.a)
        held = b"".join(p.read_bytes() for p in base.home().glob("dmem.sqlite*"))
        self.assertNotIn(PHRASE.encode("utf-8"), held)

    def test_the_log_is_append_only_again_afterwards(self):
        gone = self.retracted("Wrong")
        self.json_of("prune", gone["id"], "--apply", "--cwd", self.a)
        with closing(sqlite3.connect(base.db_path())) as conn, conn, self.assertRaises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM events")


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
