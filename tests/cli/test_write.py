"""decision-record and decision-ledger specs, at the command level."""
import json
import sqlite3
import time

from dmem import base, stores
from tests.cli.support import CliCase
from tests.support import sample_draft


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
