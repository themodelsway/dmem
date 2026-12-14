"""decision-record and decision-ledger specs, at the command level."""
import json
import shutil
import sqlite3
from contextlib import closing
import time
from pathlib import Path
from unittest import mock

from dmem import backup, base, operations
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
        with closing(sqlite3.connect(base.db_path())) as conn, conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM decisions").fetchone()[0], 0)

    def test_broken_referral_settings_do_not_fail_a_stored_change(self):
        (self.a / ".dmem" / "config.toml").write_text("[referred-projects\nbroken =\n", encoding="utf-8")
        item = self.record(self.a)
        for argv in (("edit", item["short"], "why", "A clearer reason."), ("confirm", item["short"]),
                     ("deprecate", item["short"]), ("retract", item["short"])):
            with self.subTest(command=argv[0]):
                out = self.json_of(*argv, "--cwd", self.a)
                self.assertEqual(out["items"][0]["id"], item["id"])
        with closing(sqlite3.connect(base.db_path())) as conn, conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM decisions").fetchone()[0], 1)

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
        holder = sqlite3.connect(base.db_path(), isolation_level=None)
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

    def test_rebuild_keeps_everything(self):
        first = self.record(self.a)
        self.record(self.a, links=[{"kind": "supersedes", "to": first["id"]}])
        self.json_of("edit", first["id"], "consequences", "Fairness lives in SQL.", "--cwd", self.a)
        before = self.json_of("recall", "--cwd", self.a, "--status", "any", "--project", "alpha")
        code, out, _ = self.dmem("rebuild", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertIn("3 events", out)
        self.assertEqual(self.json_of("recall", "--cwd", self.a, "--status", "any", "--project", "alpha"), before)
        self.assertEqual(self.dmem("rebuild", "--all")[0], 0)
        self.assertEqual(self.json_of("recall", "--cwd", self.a, "--status", "any", "--project", "alpha"), before)

    def test_a_damaged_file_is_named_with_the_way_out(self):
        self.record(self.a)
        path = base.db_path()
        for extra in path.parent.glob("dmem.sqlite-*"):
            extra.unlink()
        path.write_bytes(b"garbage" * 2000)
        code, _, err = self.dmem("recall", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("dmem restore", err)


class RestoreTests(CliCase):
    def take_backup(self) -> Path:
        self.assertEqual(self.dmem("backup")[0], 0)
        return max(p for p in base.backups_dir().iterdir() if "before-restore" not in p.name)

    def test_full_restore_brings_back_the_whole_file(self):
        self.record(self.a)
        folder = self.take_backup()
        self.record(self.b, title="Made after the backup")
        code, out, err = self.dmem("restore", folder)
        self.assertEqual(code, 0, err)
        self.assertIn("safety backup", out)
        self.assertEqual(self.json_of("recall", "--cwd", self.b)["items"], [])
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a)["items"]), 1)

    def test_failed_restore_puts_the_previous_state_back(self):
        self.record(self.a)
        folder = self.take_backup()
        self.record(self.b, title="Beta, after the backup")
        real, calls = backup._copy, []

        def failing(source, target):
            calls.append(1)
            if len(calls) == 2:                        # the first copy is the safety backup
                raise OSError("disk full")
            real(source, target)

        with mock.patch.object(backup, "_copy", side_effect=failing):
            code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("put back", err)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.b)["items"]), 1)

    def test_a_damaged_or_foreign_backup_changes_nothing(self):
        self.record(self.a)
        folder = self.take_backup()
        (folder / "dmem.sqlite").write_bytes(b"garbage" * 2000)
        code, _, err = self.dmem("restore", folder)
        self.assertEqual((code, "damaged" in err), (1, True))
        other = sqlite3.connect(folder / "dmem.sqlite.tmp")
        other.execute("CREATE TABLE x(y)")
        other.close()
        shutil.move(folder / "dmem.sqlite.tmp", folder / "dmem.sqlite")
        code, _, err = self.dmem("restore", folder)
        self.assertEqual(code, 1)
        self.assertIn("not a dmem database", err)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a)["items"]), 1)

    def test_one_project_comes_back_and_the_others_and_the_bindings_stay(self):
        first = self.record(self.a)
        folder = self.take_backup()
        self.json_of("retract", first["id"], "--cwd", self.a)
        self.record(self.b, title="Beta after the backup")
        gamma = self.home / "work" / "gamma"
        gamma.mkdir()
        self.dmem("init", "--cwd", gamma)
        code, _, err = self.dmem("restore", folder, "--project", "alpha", "--cwd", self.a)
        self.assertEqual(code, 0, err)
        self.assertEqual([i["status"] for i in self.json_of("recall", "--cwd", self.a, "--status", "any")["items"]],
                         ["accepted"])
        self.assertEqual(len(self.json_of("recall", "--cwd", self.b)["items"]), 1)
        self.assertEqual(self.json_of("status", "--cwd", gamma)["project"]["name"], "gamma")

    def test_restoring_a_project_this_workspace_does_not_see_is_refused(self):
        self.record(self.b)
        folder = self.take_backup()
        code, _, err = self.dmem("restore", folder, "--project", "beta", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("dmem ui", err)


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

    def test_confirming_an_agent_draft_records_the_user_as_approver(self):
        decision_id = self.unreviewed(self.a, decided_by="agent/model-a-1.2", approved_by=None)
        self.assertIsNone(self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["approved_by"])
        self.json_of("confirm", decision_id, "--cwd", self.a)
        self.assertEqual(self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["approved_by"], "user")
        self.assertEqual(self.dmem("rebuild", "--all")[0], 0)
        self.assertEqual(self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["approved_by"], "user")

    def test_an_older_database_gets_the_approver_on_first_open(self):
        decision_id = self.unreviewed(self.a, decided_by="agent/model-a-1.2", approved_by=None)
        self.json_of("confirm", decision_id, "--cwd", self.a)
        with closing(sqlite3.connect(base.db_path())) as conn, conn:   # as version 2, before the rule, left it
            conn.execute("UPDATE decisions SET approved_by = NULL WHERE id = ?", (decision_id,))
            conn.execute("PRAGMA user_version = 2")
        self.assertEqual(self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["approved_by"], "user")

    def test_confirming_the_users_own_draft_adds_no_approver(self):
        decision_id = self.unreviewed(self.a, decided_by="user", approved_by=None)
        self.json_of("confirm", decision_id, "--cwd", self.a)
        self.assertIsNone(self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["approved_by"])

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

    def test_confirm_reaches_referring_workspaces_and_survives_rebuild(self):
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
