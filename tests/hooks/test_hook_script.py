"""session-hooks spec: the hook script that the agents run (`plugins/dmem/hooks/dmem_hook.py`)."""
import ast
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import time
import unittest
from datetime import UTC, datetime, timedelta

from dmem import render
from tests.cli.support import CliCase
from tests.hooks.support import HOOK, IDENTITY, run_hook
from tests.support import PLUGIN_ROOT, needs_git, refer, worktree


class SessionStartTests(CliCase):
    def test_brief_names_the_project_count_and_skills_and_no_decision(self):
        for n in range(7):
            self.record(self.a, title=f"Choice {n}", decided_at=f"2026-0{n + 1}-01")
        self.dmem("harvest", "later", "--cwd", self.a)             # no harvest offer in this test
        result = run_hook("session-start", {"cwd": str(self.a)}, self.home)
        lines = result.stdout.splitlines()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(lines[0], "Decision memory for alpha: 7 decisions.")
        self.assertEqual(len(lines), 2)
        self.assertIn("recall-decisions", lines[1])
        self.assertIn("capture-decision", lines[1])
        self.assertNotIn("Choice", result.stdout)

    def test_a_project_with_no_decisions_yet_still_gets_the_brief(self):
        self.dmem("harvest", "later", "--cwd", self.a)
        result = run_hook("session-start", {"cwd": str(self.a)}, self.home)
        lines = result.stdout.splitlines()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(lines[0], "Decision memory for alpha: no decisions yet.")
        self.assertEqual(len(lines), 2)
        self.assertIn("capture-decision", lines[1])

    def test_a_folder_inside_the_projects_checkout_finds_it(self):
        repo = needs_git(self, self.home / "work" / "gamma")
        self.dmem("init", "--cwd", repo)
        self.record(repo)
        inner = repo / "src" / "deep"
        inner.mkdir(parents=True)
        self.assertIn("gamma", run_hook("session-start", {"cwd": str(inner)}, self.home).stdout)


class HarvestOfferTests(CliCase):
    """session-hooks spec: the harvest due line, by the same rule as `dmem harvest due`."""

    def lines(self, folder) -> list[str]:
        return run_hook("session-start", {"cwd": str(folder)}, self.home).stdout.splitlines()

    def age_cache(self, days: int) -> None:
        """Make the cached postponement `days` old, as if the user said not now that long ago."""
        self.dmem("harvest", "later", "--cwd", self.a)
        (path,) = [p for p in (self.home / "cache" / "brief").glob("*.json")
                   if json.loads(p.read_text(encoding="utf-8"))["name"] == "alpha"]
        brief = json.loads(path.read_text(encoding="utf-8"))
        brief["harvest"]["postponed"] = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
        path.write_text(json.dumps(brief), encoding="utf-8")

    def queue(self, folder) -> None:
        line = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "session_id": "s", "cwd": str(folder),
                "transcript_path": str(folder / "s.jsonl")}
        (self.home / "harvest").mkdir(exist_ok=True)
        with (self.home / "harvest" / "queue.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")

    def test_a_project_never_harvested_gets_the_offer_word_for_word(self):
        self.assertEqual(self.lines(self.a)[2], render.harvest_due(7))

    def test_not_now_and_off_print_no_offer(self):
        self.dmem("harvest", "later", "--cwd", self.a)
        self.assertEqual(len(self.lines(self.a)), 2)
        self.dmem("harvest", "schedule", "off", "--cwd", self.b)
        self.assertEqual(len(self.lines(self.b)), 2)

    def test_due_after_the_period_only_with_a_session_queued_since(self):
        self.age_cache(8)
        self.assertEqual(len(self.lines(self.a)), 2)              # nothing worked on since
        self.queue(self.a)
        self.assertEqual(self.lines(self.a)[2], render.harvest_due(7))

    def test_not_due_within_the_period(self):
        self.age_cache(3)
        self.queue(self.a)
        self.assertEqual(len(self.lines(self.a)), 2)

    def test_settings_edited_by_hand_send_the_agent_to_dmem(self):
        self.dmem("harvest", "later", "--cwd", self.a)
        settings = self.a / ".dmem" / "config.toml"
        time.sleep(0.01)
        settings.write_text(settings.read_text(encoding="utf-8").replace('"7d"', '"3d"'), encoding="utf-8")
        self.assertEqual(self.lines(self.a)[2], render.harvest_stale())
        self.assertEqual(self.dmem("harvest", "due", "--cwd", self.a)[1], "")   # postponed just now
        self.assertEqual(len(self.lines(self.a)), 2)              # the command refreshed the cache

    def test_a_cache_from_an_older_dmem_sends_the_agent_to_dmem(self):
        self.dmem("harvest", "later", "--cwd", self.a)
        for path in (self.home / "cache" / "brief").glob("*.json"):
            brief = json.loads(path.read_text(encoding="utf-8"))
            brief.pop("harvest", None)
            path.write_text(json.dumps(brief), encoding="utf-8")
        line = self.lines(self.a)[2]
        self.assertEqual(line, render.harvest_stale())
        self.assertIn('run `uv run --project "', line)

    def test_a_worktree_uses_its_main_checkouts_schedule(self):
        main = self.home / "work" / "main"
        wt = worktree(self, main, self.home / "work" / "wt")
        self.assertEqual(self.dmem("init", "--cwd", main)[0], 0)
        self.assertEqual(self.lines(wt)[2], render.harvest_due(7))
        self.dmem("harvest", "schedule", "off", "--cwd", wt)
        self.assertIn('background = false', (main / ".dmem" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(len(self.lines(wt)), 2)

    def test_the_hooks_texts_are_the_commands_texts(self):
        spec = importlib.util.spec_from_file_location("dmem_hook_copy", HOOK)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name in ("HARVEST_QUESTION", "HARVEST_DUE", "HARVEST_STALE"):
            self.assertEqual(getattr(module, name), getattr(render, name), name)


class IdentityRuleTests(CliCase):
    """The hook tells the project by the commands' own rule (the workspace folder and its binding, read from the files
    on disk), and shows nothing when no project is bound there."""

    def brief(self, folder, **env) -> str:
        return run_hook("session-start", {"cwd": str(folder)}, self.home, **env).stdout

    def test_a_clone_elsewhere_is_not_the_project_until_set_up(self):
        upstream = needs_git(self, self.home / "work" / "up")
        self.dmem("init", "--cwd", upstream)
        self.record(upstream, title="Upstream private choice", scope="project")
        clone = self.home / "work" / "clone"
        subprocess.run(["git", "clone", "-q", str(upstream), str(clone)], check=True, capture_output=True)
        self.assertEqual(self.json_of("recall", "--cwd", clone)["project"], None)
        self.assertEqual(self.brief(clone), "")

    def test_a_nested_repository_never_gets_its_parent_folders_brief(self):
        self.record(self.a, title="Parent folder choice")
        nested = needs_git(self, self.a / "vendor" / "lib")
        self.assertIn("alpha", self.brief(self.a))
        self.assertEqual(self.brief(nested), "")

    def test_a_subfolder_without_git_is_its_own_workspace(self):
        self.record(self.a)
        inner = self.a / "notes"
        inner.mkdir()
        self.assertIsNone(self.json_of("recall", "--cwd", inner)["project"])
        self.assertEqual(self.brief(inner), "")

    def test_a_subfolder_of_a_set_up_checkout_is_that_project(self):
        repo = needs_git(self, self.home / "work" / "delta")
        self.assertEqual(self.dmem("init", "--cwd", repo)[0], 0)
        self.record(repo)
        inner = repo / "src" / "api"
        inner.mkdir(parents=True)
        self.assertEqual(self.json_of("recall", "--cwd", inner)["project"]["name"], "delta")
        self.assertIn("delta", self.brief(inner))

    def test_a_worktree_gets_its_main_checkouts_brief(self):
        main = self.home / "work" / "main"
        wt = worktree(self, main, self.home / "work" / "wt")
        self.dmem("init", "--cwd", main)
        self.record(main, title="Main choice")
        self.assertIn("Decision memory for main:", self.brief(wt))

    def test_a_folder_replaced_at_the_same_path_shows_nothing(self):
        self.record(self.a, title="Private choice of the old folder", scope="project")
        shutil.rmtree(self.a)
        self.a.mkdir()
        self.assertEqual(self.brief(self.a), "")
        out = self.json_of("recall", "--query", "choice", "--cwd", self.a)
        self.assertEqual((out["project"], out["items"]), (None, []))
        self.assertEqual(self.dmem("record", "-", "--cwd", self.a, stdin="{}")[0], 1)

    def test_a_copied_worktree_pointer_gets_nothing(self):
        main = self.home / "work" / "main"
        wt = worktree(self, main, self.home / "work" / "wt")
        self.dmem("init", "--cwd", main)
        self.record(main, title="Main private choice", scope="project")
        copy = self.home / "work" / "copy"
        copy.mkdir()
        (copy / ".git").write_text((wt / ".git").read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(self.brief(copy), "")
        self.assertIsNone(self.json_of("recall", "--cwd", copy)["project"])

    def test_git_is_never_run(self):
        repo = needs_git(self, self.home / "work" / "gamma")
        self.dmem("init", "--cwd", repo)
        self.record(repo, title="Found without git")
        broken = self.home / "broken-bin"
        broken.mkdir()
        (broken / "git").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (broken / "git").chmod(0o755)
        self.assertIn("Decision memory for gamma:", self.brief(repo, path=f"{broken}{os.pathsep}/usr/bin:/bin"))

    def test_unknown_folder_prints_nothing(self):
        self.record(self.a)
        other = self.home / "elsewhere"
        other.mkdir()
        result = run_hook("session-start", {"cwd": str(other)}, self.home)
        self.assertEqual((result.returncode, result.stdout), (0, ""))


class PromptHintTests(CliCase):
    def test_prompt_about_a_decided_topic(self):
        first = self.record(self.a, topics=["logging"])
        second = self.record(self.a, topics=["logging"], title="Second logging choice")
        result = run_hook("user-prompt", {"cwd": str(self.a), "prompt": "Change the logging format to plain text"},
                          self.home)
        (line,) = result.stdout.splitlines()
        self.assertIn("Earlier decisions on logging: 2", line)
        self.assertIn(first["short"], line)
        self.assertIn(second["short"], line)
        self.assertIn("recall-decisions", line)

    def test_unrelated_prompt_prints_nothing(self):
        self.record(self.a, topics=["logging"])
        result = run_hook("user-prompt", {"cwd": str(self.a), "prompt": "Rename this variable"}, self.home)
        self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_another_projects_topic_is_never_hinted_even_when_referred(self):
        refer(self.a, self.b)
        self.record(self.a)
        self.record(self.b, topics=["caching"])
        self.json_of("recall", "--cwd", self.a)
        result = run_hook("user-prompt", {"cwd": str(self.a), "prompt": "add caching for lookups"}, self.home)
        self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_private_topic_of_another_project_never_shows(self):
        self.record(self.a)
        self.record(self.b, topics=["caching"], scope="project")
        self.json_of("recall", "--cwd", self.a)
        self.assertEqual(run_hook("user-prompt", {"cwd": str(self.a), "prompt": "caching"}, self.home).stdout, "")

    def test_at_most_three_lines(self):
        for key in ("alpha-one", "beta-two", "gamma-three", "delta-four"):
            self.record(self.a, topics=[key])
        prompt = "one two three four alpha beta gamma delta"
        lines = run_hook("user-prompt", {"cwd": str(self.a), "prompt": prompt}, self.home).stdout.splitlines()
        self.assertEqual(len(lines), 3)


class SessionEndTests(CliCase):
    def test_session_end_queues_the_session(self):
        payload = {"cwd": str(self.a), "session_id": "s-1", "transcript_path": "/tmp/t.jsonl"}
        run_hook("session-end", payload, self.home)
        run_hook("session-end", {**payload, "session_id": "s-2"}, self.home)
        lines = (self.home / "harvest" / "queue.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["session_id"] for line in lines], ["s-1", "s-2"])
        self.assertEqual(json.loads(lines[0])["transcript_path"], "/tmp/t.jsonl")

    def test_no_data_home_writes_nothing(self):
        missing = self.home / "not-initialized"
        result = run_hook("session-end", {"session_id": "s-1"}, missing)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(missing.exists())


class RobustnessTests(CliCase):
    def test_broken_input_and_missing_caches_exit_0_silently(self):
        for event, stdin in (("session-start", "{not json"), ("user-prompt", "[]"), ("bogus", "{}"), ("", "")):
            with self.subTest(event=event):
                result = run_hook(event, stdin, self.home / "nothing-here")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_fast_on_a_cached_home(self):
        for n in range(30):
            self.record(self.a, title=f"Choice {n}", topics=[f"area-{n}"])
        timings = []
        for _ in range(5):
            start = time.perf_counter()
            run_hook("user-prompt", {"cwd": str(self.a), "prompt": "area work"}, self.home)
            timings.append(time.perf_counter() - start)
        self.assertLess(statistics.median(timings), 0.1)

    def test_fast_in_a_git_checkout(self):
        repo = needs_git(self, self.home / "work" / "gamma")
        self.dmem("init", "--cwd", repo)
        for n in range(30):
            self.record(repo, title=f"Choice {n}", topics=[f"area-{n}"])
        timings = []
        for _ in range(5):
            start = time.perf_counter()
            self.assertIn("area-1", run_hook("user-prompt", {"cwd": str(repo), "prompt": "area 1"}, self.home).stdout)
            timings.append(time.perf_counter() - start)
        self.assertLess(statistics.median(timings), 0.1)


class ScriptRuleTests(unittest.TestCase):
    def test_parses_as_python_3_9(self):
        ast.parse(HOOK.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_the_identity_rule_it_loads_parses_as_python_3_9(self):
        ast.parse(IDENTITY.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_imports_only_the_standard_library_and_never_a_store(self):
        allowed = {"__future__", "json", "os", "re", "sys", "datetime", "pathlib", "typing", "importlib", "collections",
                   "dataclasses"}                          # no subprocess: the hook never runs git
        for script in (HOOK, IDENTITY):
            tree = ast.parse(script.read_text(encoding="utf-8"))
            names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
            self.assertEqual(names - allowed, set(), script.name)

    def test_system_python3_runs_it(self):
        python3 = shutil.which("python3")
        if python3 is None:
            self.skipTest("no python3 on the path")
        result = subprocess.run([python3, "-I", str(HOOK), "session-start"], input="{}", capture_output=True,
                                text=True, timeout=30, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_hooks_file_declares_the_three_events(self):
        config = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual(set(config), {"SessionStart", "UserPromptSubmit", "SessionEnd"})
        for event, groups in config.items():
            (command,) = [h["command"] for g in groups for h in g["hooks"]]
            self.assertIn('"${CLAUDE_PLUGIN_ROOT}/hooks/dmem_hook.py"', command, event)

    def test_declared_timeouts_fit_every_host(self):
        config = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        for event, groups in config.items():
            for hook in (h for g in groups for h in g["hooks"]):
                self.assertLessEqual(hook["timeout"], 3, event)   # Codex clamps SessionEnd to 3 seconds


if __name__ == "__main__":
    unittest.main()
