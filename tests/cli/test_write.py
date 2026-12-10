"""decision-record and decision-ledger specs, at the command level."""
import json
import shutil
import sqlite3
import time
from pathlib import Path
from unittest import mock

from dmem import backup, base, operations, stores
from tests.cli.support import CliCase
from tests.support import sample_draft, refer


class RecordTests(CliCase):
    def test_minimal_record_defaults(self):
        draft = sample_draft(scope=None)
        out = self.json_of("record", "-", "--cwd", self.a, stdin=json.dumps(draft))
        (item,) = out["items"]
        self.assertEqual((item["scope"], item["status"], item["review"], item["precision"]),
                         ("project", "accepted", "confirmed", "exact"))
        self.assertEqual(item["valid_from"], item["decided_at"])
        self.assertIsNone(item["valid_until"])
        self.assertTrue(item["id"].startswith("D-"))

    def test_validation_messages_reach_stderr_and_nothing_is_stored(self):
        cases = [(sample_draft(why=None), "why is required"),
                 (sample_draft(why="x" * 412), "why is 412 characters; keep it to 280 (2-3 lines)"),
                 (sample_draft(decided_by="team"), "user, agent, agent/<model>"),
                 (sample_draft(scope="business"), "tech, project"),
                 (sample_draft(excerpt="raw"), "excerpt is not a decision field"),
                 (sample_draft(topics=["area-a//item-a"]), "area-a//item-a"),
                 ([sample_draft(), sample_draft(title="t" * 81), sample_draft()], "[2] title is")]
        for raw, message in cases:
            with self.subTest(message=message):
                code, _, err = self.dmem("record", "-", "--cwd", self.a, stdin=json.dumps(raw))
                self.assertEqual(code, 1)
                self.assertIn(message, err)
        self.assertFalse(base.projects_dir().exists() and any(base.projects_dir().iterdir()))

    def test_month_precision_and_normalized_topics(self):
        item = self.record(self.a, decided_at="2026-05", topics=["AREA-A/Item B"])
        self.assertEqual((item["decided_at"], item["precision"], item["topics"]), ("2026-05", "month", ["area-a/item-b"]))
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a, "--topic", "area-a")["items"]), 1)

    def test_supersede_link_and_back_link(self):
        old = self.record(self.a, decided_at="2026-03-02")
        new = self.record(self.a, decided_at="2026-11-27", links=[{"kind": "supersedes", "to": old["short"]}])
        card = self.json_of("show", old["id"], "--cwd", self.a)["items"][0]
        self.assertEqual((card["status"], card["valid_until"]), ("superseded", "2026-11-27T00:00:00+00:00"))
        self.assertEqual(card["links"], {"superseded_by": [new["id"]]})

    def test_link_to_unknown_and_into_another_project(self):
        other = self.record(self.b)
        for target in ("ZZZZZZ", other["id"]):
            with self.subTest(target=target):
                code, _, err = self.dmem("record", "-", "--cwd", self.a, stdin=json.dumps(
                    sample_draft(links=[{"kind": "depends_on", "to": target}])))
                self.assertEqual(code, 1)
                self.assertIn(target, err)
                self.assertIn("within one project", err)


class ChangeTests(CliCase):
    def test_edit_over_limit_leaves_title(self):
        item = self.record(self.a)
        code, _, err = self.dmem("edit", item["short"], "title", "t" * 81, "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("title is 81 characters", err)
        self.assertEqual(self.json_of("show", item["id"], "--cwd", self.a)["items"][0]["title"], "Option A for sync")

    def test_history_after_two_edits(self):
        item = self.record(self.a)
        self.json_of("edit", item["id"], "why", "Second reason.", "--cwd", self.a)
        self.json_of("edit", item["id"], "why", "Third reason.", "--cwd", self.a)
        history = self.json_of("show", item["id"], "--history", "--cwd", self.a)["items"][0]["history"]
        self.assertEqual([h["kind"] for h in history], ["recorded", "edited", "edited"])
        self.assertEqual((history[1]["old"], history[2]["new"]), ("Option B needs a server nobody runs.", "Third reason."))
        self.assertTrue(all(h["at"] for h in history))

    def test_deprecate_with_note(self):
        item = self.record(self.a)
        card = self.json_of("deprecate", item["id"], "--note", "service retired", "--cwd", self.a)["items"][0]
        self.assertEqual(card["status"], "deprecated")
        shown = self.json_of("show", item["id"], "--cwd", self.a)["items"][0]
        self.assertEqual(shown["note"], "service retired")
        self.assertIsNotNone(shown["valid_until"])
        self.assertEqual(self.dmem("deprecate", item["id"], "--cwd", self.a)[0], 1)

    def test_retracted_is_hidden_unless_asked(self):
        item = self.record(self.a)
        self.json_of("retract", item["id"], "--cwd", self.a)
        self.assertEqual(self.json_of("recall", "--cwd", self.a)["items"], [])
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a, "--status", "any")["items"]), 1)


class LedgerTests(CliCase):
    def test_reader_is_not_blocked_by_a_writer(self):
        self.record(self.a)
        (pid,) = stores.project_ids_on_disk()
        holder = sqlite3.connect(base.project_store_path(pid), isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        holder.execute("INSERT INTO meta(key, value) VALUES('held', '1')")
        try:
            started = time.monotonic()
            out = self.json_of("recall", "--cwd", self.a)
            self.assertLess(time.monotonic() - started, 2.0)
            self.assertEqual(len(out["items"]), 1)
        finally:
            holder.execute("ROLLBACK")
            holder.close()

    def test_reader_does_not_wait_when_the_commons_is_behind_and_locked(self):
        refer(self.b, self.a)
        self.record(self.a)
        with mock.patch.object(operations, "_project_changes", side_effect=RuntimeError("stopped")):
            self.assertEqual(self.dmem("record", "-", "--cwd", self.a, stdin=json.dumps(sample_draft(title="Behind")))[0], 1)
        holder = sqlite3.connect(base.commons_path(), isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        try:
            started = time.monotonic()
            out = self.json_of("recall", "--cwd", self.a)
            self.assertLess(time.monotonic() - started, 2.0)
            self.assertEqual(len(out["items"]), 2)
        finally:
            holder.execute("ROLLBACK")
            holder.close()
        self.json_of("recall", "--cwd", self.a)
        self.assertEqual(len(self.json_of("recall", "--query", "behind", "--cwd", self.b)["items"]), 1)

    def test_rebuild_keeps_everything(self):
        first = self.record(self.a)
        self.record(self.a, links=[{"kind": "supersedes", "to": first["id"]}])
        self.json_of("edit", first["id"], "consequences", "Fairness lives in SQL.", "--cwd", self.a)
        before = self.json_of("recall", "--cwd", self.a, "--status", "any", "--project", "alpha")
        code, out, _ = self.dmem("rebuild", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertIn("3 events", out)
        self.assertEqual(self.json_of("recall", "--cwd", self.a, "--status", "any", "--project", "alpha"), before)

    def test_damaged_project_store_does_not_stop_other_projects(self):
        self.record(self.a)
        self.record(self.b, title="Beta")
        registry = stores.open_store(base.registry_path(), "registry")
        alpha = next(p for p in stores.project_ids_on_disk()
                     if registry.conn.execute("SELECT name FROM projects WHERE id = ?", (p,)).fetchone()[0] == "alpha")
        registry.close()
        path = base.project_store_path(alpha)
        for extra in path.parent.glob("store.sqlite-*"):
            extra.unlink()
        path.write_bytes(b"garbage" * 2000)
        code, _, err = self.dmem("recall", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn(alpha, err)
        self.assertIn("dmem restore", err)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.b)["items"]), 1)


class RestoreTests(CliCase):
    def take_backup(self) -> Path:
        self.assertEqual(self.dmem("backup")[0], 0)
        return max(p for p in base.backups_dir().iterdir() if "before-restore" not in p.name)

    def test_full_restore_removes_a_project_made_after_the_backup(self):
        self.record(self.a)
        folder = self.take_backup()
        self.record(self.b, title="Made after the backup")
        code, out, err = self.dmem("restore", folder)
        self.assertEqual(code, 0, err)
        self.assertIn("Removed 1 project store", out)
        self.assertEqual(len(stores.project_ids_on_disk()), 1)
        self.assertEqual(self.json_of("recall", "--cwd", self.b)["items"], [])
        safety = next(p for p in base.backups_dir().iterdir() if "before-restore" in p.name)
        self.assertEqual(len(list((safety / "projects").glob("*/store.sqlite"))), 2)

    def test_failed_restore_puts_the_previous_state_back(self):
        self.record(self.a)
        folder = self.take_backup()
        self.record(self.a, title="Second, after the backup")
        self.record(self.b, title="Beta, after the backup")
        real, calls = backup._copy_in, []

        def failing(files):
            calls.append(1)
            if len(calls) == 1:
                first = dict([next(iter(files.items()))])
                real(first)
                raise OSError("disk full")
            real(files)

        with mock.patch.object(backup, "_copy_in", side_effect=failing):
            code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("put back", err)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a)["items"]), 2)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.b)["items"]), 1)

    def test_a_backup_missing_a_project_store_changes_nothing(self):
        self.record(self.a)
        self.record(self.b, title="Beta")
        folder = self.take_backup()
        (gone,) = list((folder / "projects").glob("*/store.sqlite"))[:1]
        gone.unlink()
        code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("not a complete backup", err)
        self.assertEqual(len(stores.project_ids_on_disk()), 2)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a)["items"]), 1)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.b)["items"]), 1)

    def test_a_project_made_while_the_backup_runs_is_in_it(self):
        self.record(self.a)
        listed_before = backup.live_files()
        self.record(self.b, title="Made during the backup")
        with mock.patch.object(backup, "live_files", return_value=listed_before):
            folder = backup.backup()["path"]
        self.record(self.b, title="After the backup")
        code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 0, err)
        self.assertEqual([i["title"] for i in self.json_of("recall", "--cwd", self.b)["items"]],
                         ["Made during the backup"])

    def test_a_registered_project_whose_store_was_left_out_changes_nothing(self):
        self.record(self.a)
        self.record(self.b, title="Beta")
        folder = self.take_backup()
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        gone = next(rel for rel in manifest["files"] if rel.startswith("projects/"))
        (folder / gone).unlink()
        del manifest["files"][gone]
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("lacks the stores of registered projects", err)
        self.assertEqual(len(stores.project_ids_on_disk()), 2)

    def test_a_file_of_the_wrong_kind_changes_nothing(self):
        self.record(self.a)
        folder = self.take_backup()
        (project,) = list((folder / "projects").glob("*/store.sqlite"))
        shutil.copyfile(folder / "commons" / "store.sqlite", project)
        code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("not a project store", err)

    def test_a_backup_without_its_list_restores_only_single_projects(self):
        self.record(self.a)
        folder = self.take_backup()
        (folder / "manifest.json").unlink()
        code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("--project", err)
        self.assertEqual(self.dmem("restore", folder, "--project", "alpha")[0], 0)

    def test_backup_without_a_registry_is_not_a_full_backup(self):
        self.record(self.a)
        folder = self.take_backup()
        (folder / "registry.sqlite").unlink()
        code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("not a full backup", err)


class LinkTests(CliCase):
    def test_supersede_after_recording(self):
        old = self.record(self.a, decided_at="2026-03-02")
        new = self.record(self.a, title="Later choice", decided_at="2026-11-27")
        out = self.json_of("link", new["short"], "--supersedes", old["short"], "--cwd", self.a)
        self.assertEqual(out["items"][0]["id"], new["id"])
        card = self.json_of("show", old["id"], "--cwd", self.a)["items"][0]
        self.assertEqual(card["status"], "superseded")

    def test_refusals_exit_1(self):
        mine, theirs = self.record(self.a), self.record(self.b)
        cases = [(("link", mine["short"], "--depends-on", theirs["id"]), "stay within one project"),
                 (("link", mine["short"], "--reaffirms", mine["short"]), "cannot link to itself")]
        for argv, message in cases:
            with self.subTest(message=message):
                code, _, err = self.dmem(*argv, "--cwd", self.a)
                self.assertEqual(code, 1)
                self.assertIn(message, err)

    def test_repeat_says_the_link_exists_and_exits_0(self):
        first, second = self.record(self.a), self.record(self.a, title="Second")
        self.json_of("link", second["short"], "--depends-on", first["short"], "--cwd", self.a)
        code, out, _ = self.dmem("link", second["short"], "--depends-on", first["short"], "--cwd", self.a,
                                 "--format", "text")
        self.assertEqual(code, 0)
        self.assertIn("already exists", out)

    def test_one_kind_is_required(self):
        first = self.record(self.a)
        code, _, err = self.dmem("link", first["short"], "--cwd", self.a)
        self.assertEqual(code, 2)
        self.assertIn("one of the arguments", err)


class ConfirmTests(CliCase):
    def unreviewed(self, folder, **changes):
        (stored,) = operations.record(folder, sample_draft(**changes), review="unreviewed")
        return stored["id"]

    def test_confirm_a_harvested_decision(self):
        decision_id = self.unreviewed(self.a)
        code, out, _ = self.dmem("recall", "--cwd", self.a, "--format", "text")
        self.assertIn("(unreviewed)", out)
        item = self.json_of("confirm", decision_id, "--cwd", self.a)["items"][0]
        self.assertEqual(item["review"], "confirmed")
        history = self.json_of("show", decision_id, "--history", "--cwd", self.a)["items"][0]["history"]
        self.assertEqual(history[-1]["kind"], "confirmed")
        code, out, _ = self.dmem("recall", "--cwd", self.a, "--format", "text")
        self.assertNotIn("unreviewed", out)
        del code

    def test_confirming_again_changes_nothing(self):
        decision_id = self.unreviewed(self.a)
        self.json_of("confirm", decision_id, "--cwd", self.a)
        out = self.json_of("confirm", decision_id, "--cwd", self.a)
        self.assertIn("Already confirmed", out["note"])
        history = self.json_of("show", decision_id, "--history", "--cwd", self.a)["items"][0]["history"]
        self.assertEqual([h["kind"] for h in history].count("confirmed"), 1)

    def test_an_unknown_id_confirms_nothing(self):
        decision_id = self.unreviewed(self.a)
        code, _, err = self.dmem("confirm", decision_id, "D-UNKNOWN0", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("Nothing was confirmed", err)
        self.assertEqual(self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["review"], "unreviewed")

    def test_confirm_reaches_the_commons_and_survives_rebuild(self):
        refer(self.b, self.a)
        decision_id = self.unreviewed(self.a)
        self.json_of("confirm", decision_id, "--cwd", self.a)
        self.assertEqual(self.json_of("recall", "--cwd", self.b, "--topic", "area-a")["items"][0]["review"], "confirmed")
        self.assertEqual(self.dmem("rebuild", "--all")[0], 0)
        self.assertEqual(self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["review"], "confirmed")

    def test_review_filter(self):
        for n in range(2):
            self.unreviewed(self.a, title=f"Harvested {n}")
        for n in range(3):
            self.record(self.a, title=f"Captured {n}")
        out = self.json_of("recall", "--cwd", self.a, "--review", "unreviewed")
        self.assertEqual(sorted(i["title"] for i in out["items"]), ["Harvested 0", "Harvested 1"])
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a, "--review", "confirmed")["items"]), 3)
