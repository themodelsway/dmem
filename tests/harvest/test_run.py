"""harvest spec: scan, windows, ingest and the done state, through the `dmem harvest` commands."""
import json
from unittest import mock

from dmem import operations, render, stores
from dmem.harvest import run

from tests.harvest.support import HarvestCase, ask_and_answer, claude_record, write_lines
from tests.support import git_checkout, needs_git, refer, sample_draft


class WindowsTests(HarvestCase):
    def test_question_and_answer_in_this_projects_transcript(self):
        self.transcript(self.a, ask_and_answer(self.a))
        out = self.windows(self.a)
        (found,) = out["windows"]
        self.assertEqual((out["kind"], found["signal"], found["at"]), ("harvest-windows", "ask-answer", "2026-11-01T10:01:00Z"))
        self.assertEqual(found["source"]["kind"], "claude-transcript")
        self.assertEqual(out["remaining"], 0)

    def test_another_projects_transcript_gives_nothing(self):
        self.transcript(self.b, ask_and_answer(self.b))
        self.assertEqual(self.windows(self.a)["windows"], [])

    def test_codex_session_rule(self):
        records = [{"type": "session_meta", "payload": {"cwd": str(self.a)}},
                   {"type": "response_item", "timestamp": "2026-11-02T09:00:00Z",
                    "payload": {"type": "message", "role": "user",
                                "content": [{"type": "input_text", "text": "From now on, never use option B."}]}}]
        write_lines(self.codex / "sessions" / "2026" / "11" / "02" / "rollout-1.jsonl", records)
        (found,) = self.windows(self.a)["windows"]
        self.assertEqual((found["signal"], found["source"]["kind"]), ("rule", "codex-session"))

    def test_an_archived_codex_session_keeps_its_windows(self):
        rule = {"type": "response_item", "timestamp": "2026-11-02T09:00:00Z",
                "payload": {"type": "message", "role": "user",
                            "content": [{"type": "input_text", "text": "From now on, never use option B."}]}}
        live = write_lines(self.codex / "sessions" / "2026" / "11" / "02" / "rollout-7.jsonl",
                           [{"type": "session_meta", "payload": {"cwd": str(self.a)}}, rule])
        write_lines(self.codex / "archived_sessions" / "rollout-8.jsonl",
                    [{"type": "session_meta", "payload": {"cwd": str(self.b)}}, rule])
        (before,) = self.windows(self.a)["windows"]
        archived = self.codex / "archived_sessions" / live.name
        live.rename(archived)
        (after,) = self.windows(self.a)["windows"]
        self.assertEqual(after["id"], before["id"])

    def test_memory_instructions_and_designs(self):
        from dmem.harvest import sources  # pylint: disable=import-outside-toplevel
        memory = self.claude / "projects" / sources.slug(str(self.a.resolve())) / "memory"
        memory.mkdir(parents=True)
        write_lines(memory.parent / "s0.jsonl", [claude_record("user", self.a.resolve(), "u0", "Hello.")])
        (memory / "MEMORY.md").write_text("- index\n", encoding="utf-8")
        (memory / "rule.md").write_text("---\nname: x\n---\nAlways use option A for sync.\n", encoding="utf-8")
        (self.a / "AGENTS.md").write_text("# Rules\n\n## Sync\nUse option A for sync; option B needs a server.\n",
                                          encoding="utf-8")
        design = self.a / "openspec" / "changes" / "archive" / "2026-01-02-sync" / "design.md"
        design.parent.mkdir(parents=True)
        design.write_text("# Design\n\n### D1. Option A\nEach node polls once a minute, so no server runs.\n\n"
                          "### D2. Interval\nOne minute keeps the delay acceptable for every user.\n", encoding="utf-8")
        signals = sorted((w["signal"], w["at"]) for w in self.windows(self.a)["windows"]
                         if w["signal"] in ("design", "memory", "instruction"))
        self.assertEqual([s for s, _ in signals], ["design", "design", "instruction", "memory"])
        self.assertEqual(signals[0][1], "2026-01-02")

    def test_limit_and_order(self):
        records = [claude_record("user", self.a, f"u{n}", f"Always use option {n}.", at=f"2026-11-0{n + 1}T10:00:00Z")
                   for n in range(4)]
        self.transcript(self.a, records)
        out = self.windows(self.a, limit=3)
        self.assertEqual([w["at"][:10] for w in out["windows"]], ["2026-11-01", "2026-11-02", "2026-11-03"])
        self.assertEqual(out["remaining"], 1)

    def test_secret_never_printed(self):
        self.transcript(self.a, [claude_record("user", self.a, "u1", "Always pass api_key = sk-abcdefghijklmnopqrstuvwx")])
        code, out, _ = self.dmem("harvest", "windows", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertNotIn("sk-abc", out)


class OwnershipTests(HarvestCase):
    """A source counts only when the working folder it records belongs to the project."""

    def test_a_folder_with_the_same_lossy_name_gives_nothing(self):
        from dmem.harvest import sources  # pylint: disable=import-outside-toplevel
        twin = self.home / "work" / "al_pha"
        mine = self.home / "work" / "al-pha"
        twin.mkdir()
        mine.mkdir()
        self.dmem("init", "--cwd", mine)
        self.record(mine)
        folder = self.claude / "projects" / sources.slug(str(mine.resolve()))
        write_lines(folder / "s1.jsonl", ask_and_answer(twin.resolve()))
        (folder / "memory").mkdir()
        (folder / "memory" / "rule.md").write_text("Always use option C for builds.\n", encoding="utf-8")
        self.assertEqual(self.windows(mine)["windows"], [])

    def test_a_transcript_without_a_working_folder_gives_nothing(self):
        records = [{k: v for k, v in r.items() if k != "cwd"} for r in ask_and_answer(self.a)]
        from dmem.harvest import sources  # pylint: disable=import-outside-toplevel
        write_lines(self.claude / "projects" / sources.slug(str(self.a.resolve())) / "s1.jsonl", records)
        self.assertEqual(self.windows(self.a)["windows"], [])

    def test_a_nested_repository_is_another_project(self):
        nested = self.a / "vendor" / "lib"
        (nested / ".git").mkdir(parents=True)
        self.transcript(nested, ask_and_answer(nested.resolve()))
        self.assertEqual(self.windows(self.a)["windows"], [])

    def test_history_at_an_old_folder_now_another_projects_is_left_out(self):
        old_place = self.home / "work" / "first"
        needs_git(self, old_place)
        self.dmem("init", "--cwd", old_place)
        self.record(old_place)
        new_place = self.home / "work" / "first-moved"
        old_place.rename(new_place)
        with mock.patch("dmem.cli.project.confirm_in_terminal", return_value=True):  # the user confirms
            self.json_of("project", "link", old_place, "--cwd", new_place)
        self.record(new_place, title="Seen after the move")
        git_checkout(old_place)
        self.dmem("init", "--cwd", old_place)
        self.record(old_place, title="Another repository at the old folder")
        self.transcript(old_place, ask_and_answer(old_place.resolve()))
        self.assertEqual(self.windows(new_place)["windows"], [])
        self.assertEqual(len(self.windows(old_place)["windows"]), 1)

    def test_a_nested_workspace_without_git_is_another_project(self):
        child = self.a / "tools" / "child"
        (child / ".dmem").mkdir(parents=True)                # set up before it was moved under alpha
        (child / ".dmem" / "config.toml").write_text("", encoding="utf-8")
        self.dmem("init", "--cwd", child)
        self.record(child)
        self.transcript(child, ask_and_answer(child.resolve()))
        self.assertEqual(self.windows(self.a)["windows"], [])
        self.assertEqual(len(self.windows(child)["windows"]), 1)

    def test_a_linked_file_leading_outside_the_project_is_left_out(self):
        outside = self.home / "elsewhere"
        outside.mkdir()
        (outside / "notes.md").write_text("# Rules\n\n## Sync\nUse option A for sync; option B needs a server.\n",
                                          encoding="utf-8")
        (self.a / "AGENTS.md").symlink_to(outside / "notes.md")
        (self.a / "openspec" / "changes" / "c1").mkdir(parents=True)
        (self.a / "openspec" / "changes" / "c1" / "design.md").symlink_to(outside / "notes.md")
        self.record(self.a)
        self.assertEqual(self.windows(self.a)["windows"], [])

    def test_a_subfolder_without_git_is_not_the_projects(self):
        inner = self.a / "src"
        inner.mkdir()
        self.transcript(inner, ask_and_answer(inner.resolve()))
        self.assertEqual(self.windows(self.a)["windows"], [])

    def test_a_subfolder_of_a_checkout_counts(self):
        repo = needs_git(self, self.home / "work" / "gamma")
        self.assertEqual(self.dmem("init", "--cwd", repo)[0], 0)
        inner = repo / "src"
        inner.mkdir()
        self.transcript(inner, ask_and_answer(inner.resolve()))
        self.assertEqual(len(self.windows(repo)["windows"]), 1)


class ScanAndIngestTests(HarvestCase):
    def test_scan_counts_without_text(self):
        records = [claude_record("user", self.a, f"u{n}", f"Always use option {n}.") for n in range(3)]
        self.transcript(self.a, records)
        out = self.json_of("harvest", "scan", "--cwd", self.a)
        self.assertEqual(out["sources"], [{"kind": "claude-transcript", "files": 1, "windows": 3,
                                           "chars": out["total"]["chars"]}])
        self.assertNotIn("option 1", json.dumps(out))

    def test_ingest_records_unreviewed_and_marks_windows_done(self):
        self.transcript(self.a, ask_and_answer(self.a))
        (found,) = self.windows(self.a)["windows"]
        draft = sample_draft(source=found["source"], decided_at=found["at"])
        out = self.json_of("harvest", "ingest", "-", "--cwd", self.a,
                           stdin=json.dumps({"windows": [found["id"]], "drafts": [draft]}))
        (item,) = out["items"]
        self.assertEqual((item["review"], out["windows_done"], out["undated"]), ("unreviewed", 1, []))
        self.assertNotIn("note", out)
        self.assertEqual(self.windows(self.a)["windows"], [])
        self.assertEqual(self.json_of("harvest", "scan", "--cwd", self.a)["sources"], [])

    def test_repeated_source_is_skipped(self):
        self.transcript(self.a, ask_and_answer(self.a))
        (found,) = self.windows(self.a)["windows"]
        payload = json.dumps({"windows": [found["id"]], "drafts": [sample_draft(source=found["source"])]})
        self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=payload)
        out = self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=payload)
        self.assertEqual((out["items"], out["repeats"]), ([], ["Option A for sync"]))

    def test_a_draft_without_its_windows_time_is_named(self):
        self.transcript(self.a, ask_and_answer(self.a))
        (found,) = self.windows(self.a)["windows"]
        out = self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=json.dumps(
            {"windows": [found["id"]], "drafts": [sample_draft(source=found["source"])]}))
        self.assertEqual(out["undated"], ["Option A for sync"])
        self.assertEqual(out["note"], render.UNDATED_NOTE.format(count=1))

    def test_window_with_no_decision_is_just_marked_done(self):
        self.transcript(self.a, ask_and_answer(self.a))
        (found,) = self.windows(self.a)["windows"]
        out = self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=json.dumps({"windows": [found["id"]]}))
        self.assertEqual(out["items"], [])
        self.assertEqual(self.windows(self.a)["windows"], [])

    def test_bad_input_and_bad_draft_store_nothing(self):
        code, _, err = self.dmem("harvest", "ingest", "-", "--cwd", self.a, stdin="[]")
        self.assertEqual(code, 1)
        self.assertIn('ingest needs {"windows"', err)
        bad = json.dumps({"windows": ["W-1"], "drafts": [sample_draft(why=None)]})
        code, _, err = self.dmem("harvest", "ingest", "-", "--cwd", self.a, stdin=bad)
        self.assertEqual(code, 1)
        self.assertIn("why is required", err)


class ProgressTests(HarvestCase):
    def test_two_drafts_with_one_source_in_a_batch_store_one(self):
        self.transcript(self.a, ask_and_answer(self.a))
        (found,) = self.windows(self.a)["windows"]
        drafts = [sample_draft(source=found["source"]), sample_draft(source=found["source"], title="Same again")]
        out = self.json_of("harvest", "ingest", "-", "--cwd", self.a,
                           stdin=json.dumps({"windows": [found["id"]], "drafts": drafts}))
        self.assertEqual((len(out["items"]), out["repeats"]), (1, ["Same again"]))

    def test_a_moved_project_keeps_its_progress(self):
        (self.a / "AGENTS.md").write_text("# Rules\n\n## Sync\nUse option A for sync; option B needs a server.\n",
                                          encoding="utf-8")
        self.record(self.a)
        (found,) = self.windows(self.a)["windows"]
        self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=json.dumps({"windows": [found["id"]]}))
        moved = self.a.parent / "alpha-moved"
        self.a.rename(moved)
        with mock.patch("dmem.cli.project.confirm_in_terminal", return_value=True):  # the user confirms
            self.json_of("project", "link", self.a, "--cwd", moved)
        self.assertEqual(self.windows(moved)["windows"], [])

    def test_an_edited_section_is_offered_again(self):
        agents = self.a / "AGENTS.md"
        agents.write_text("# Rules\n\n## Storage\nWe always use SQLite for local data; it needs no server.\n",
                          encoding="utf-8")
        self.record(self.a)
        (found,) = self.windows(self.a)["windows"]
        self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=json.dumps({"windows": [found["id"]]}))
        self.assertEqual(self.windows(self.a)["windows"], [])
        agents.write_text("# Rules\n\n## Storage\nWe use Postgres now; SQLite could not take two writers.\n",
                          encoding="utf-8")
        (edited,) = self.windows(self.a)["windows"]
        self.assertNotEqual(edited["id"], found["id"])
        self.assertIn("Postgres", edited["text"])

    def test_windows_keep_their_ids_after_a_move(self):
        (self.a / "AGENTS.md").write_text("# Rules\n\n## Sync\nUse option A for sync; option B needs a server.\n",
                                          encoding="utf-8")
        self.record(self.a)
        before = [w["id"] for w in self.windows(self.a)["windows"]]
        moved = self.a.parent / "alpha-moved"
        self.a.rename(moved)
        with mock.patch("dmem.cli.project.confirm_in_terminal", return_value=True):  # the user confirms
            self.json_of("project", "link", self.a, "--cwd", moved)
        self.assertTrue(before)
        self.assertEqual([w["id"] for w in self.windows(moved)["windows"]], before)


class PendingSupersedeTests(HarvestCase):
    def ingest_superseding(self, target_id):
        draft = sample_draft(title="Harvested replacement", source={"kind": "doc", "ref": "AGENTS.md#sync"},
                             links=[{"kind": "supersedes", "to": target_id}])
        return self.json_of("harvest", "ingest", "-", "--cwd", self.a,
                            stdin=json.dumps({"windows": [], "drafts": [draft]}))["items"][0]

    def status(self, decision_id):
        return self.json_of("show", decision_id, "--cwd", self.a)["items"][0]["status"]

    def test_an_unreviewed_draft_does_not_close_the_decision_it_supersedes(self):
        original = self.record(self.a, title="Confirmed original")
        self.ingest_superseding(original["id"])
        self.assertEqual(self.status(original["id"]), "accepted")

    def test_confirming_it_closes_the_superseded_decision(self):
        original = self.record(self.a, title="Confirmed original")
        draft = self.ingest_superseding(original["id"])
        self.json_of("confirm", draft["id"], "--cwd", self.a)
        self.assertEqual(self.status(original["id"]), "superseded")

    def test_rejecting_it_leaves_the_original_in_effect(self):
        refer(self.b, self.a)
        original = self.record(self.a, title="Confirmed original")
        draft = self.ingest_superseding(original["id"])
        self.json_of("retract", draft["id"], "--cwd", self.a)
        self.assertEqual(self.status(original["id"]), "accepted")
        titles = [i["title"] for i in self.json_of("recall", "--cwd", self.b, "--topic", "area-a")["items"]]
        self.assertEqual(titles, ["Confirmed original"])


class ScheduleTests(HarvestCase):
    """harvest spec: the schedule setting, `harvest schedule`, `later`, `due`, and the last harvest time."""

    def settings(self) -> str:
        return (self.a / ".dmem" / "config.toml").read_text(encoding="utf-8")

    def state(self) -> dict:
        with stores.opened() as store:
            _, project = operations.project_here(store, self.a)
            assert project is not None
            return run.load_state(store, project["id"])

    def test_new_settings_hold_the_default_schedule(self):
        self.assertIn('[harvest]\nbackground = true\nfrequency = "7d"', self.settings())

    def test_schedule_rewrites_only_its_table(self):
        refer(self.a, self.b)
        self.json_of("harvest", "schedule", "30d", "--cwd", self.a)
        self.assertIn('frequency = "30d"', self.settings())
        self.assertIn("[referred-projects]", self.settings())
        self.assertEqual(self.settings().count("[harvest]"), 1)
        self.assertEqual(self.dmem("harvest", "due", "--cwd", self.a)[1], "")   # answered: not now either
        out = self.json_of("harvest", "schedule", "off", "--cwd", self.a)
        self.assertEqual((out["background"], out["days"]), (False, 30))     # off keeps the period

    def test_a_bad_value_is_named(self):
        path = self.a / ".dmem" / "config.toml"
        path.write_text(path.read_text(encoding="utf-8").replace('"7d"', '"weekly"'), encoding="utf-8")
        code, _, err = self.dmem("harvest", "due", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("frequency", err)

    def test_due_until_not_now(self):
        self.assertEqual(self.dmem("harvest", "due", "--cwd", self.a)[1].strip(), render.harvest_due(7))
        self.json_of("harvest", "later", "--cwd", self.a)
        self.assertEqual(self.dmem("harvest", "due", "--cwd", self.a)[1], "")

    def test_the_harvest_is_complete_only_when_no_window_is_left(self):
        self.transcript(self.a, ask_and_answer(self.a))
        (found,) = self.windows(self.a)["windows"]
        self.assertIsNone(self.state()["last"])
        self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=json.dumps({"windows": [found["id"]]}))
        self.assertEqual(self.windows(self.a)["windows"], [])
        self.assertIsNotNone(self.state()["last"])
