"""harvest spec: scan, windows, ingest and the done state, through the `dmem harvest` commands."""
import json

from dmem import base
from tests.harvest.support import HarvestCase, ask_and_answer, claude_record, write_lines
from tests.support import opened_files, sample_draft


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

    def test_memory_instructions_and_designs(self):
        from dmem.harvest import sources  # pylint: disable=import-outside-toplevel
        memory = self.claude / "projects" / sources.slug(str(self.a.resolve())) / "memory"
        memory.mkdir(parents=True)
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
        self.assertEqual((item["review"], out["windows_done"]), ("unreviewed", 1))
        self.assertEqual(self.windows(self.a)["windows"], [])
        self.assertEqual(self.json_of("harvest", "scan", "--cwd", self.a)["sources"], [])

    def test_repeated_source_is_skipped(self):
        self.transcript(self.a, ask_and_answer(self.a))
        (found,) = self.windows(self.a)["windows"]
        payload = json.dumps({"windows": [found["id"]], "drafts": [sample_draft(source=found["source"])]})
        self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=payload)
        out = self.json_of("harvest", "ingest", "-", "--cwd", self.a, stdin=payload)
        self.assertEqual((out["items"], out["repeats"]), ([], ["Option A for sync"]))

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

    def test_opens_only_this_projects_store(self):
        self.record(self.a)
        self.record(self.b)
        self.transcript(self.a, ask_and_answer(self.a))
        for argv in (("harvest", "scan"), ("harvest", "windows")):
            with opened_files() as seen:
                code, _, err = self.dmem(*argv, "--cwd", self.a)
            self.assertEqual(code, 0, err)
            touched = {p for p in seen if p.startswith(str(base.projects_dir()))}
            self.assertEqual(len(touched), 1, touched)
