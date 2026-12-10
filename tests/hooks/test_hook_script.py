"""session-hooks spec: the hook script that the agents run (`plugins/dmem/hooks/dmem_hook.py`)."""
import ast
import json
import os
import re
import shutil
import statistics
import subprocess
import time
import unittest

from tests.cli.support import CliCase
from tests.hooks.support import HOOK, IDENTITY, run_hook
from tests.support import PLUGIN_ROOT, needs_git, refer


class SessionStartTests(CliCase):
    def test_brief_names_the_project_count_recent_and_skills(self):
        for n in range(7):
            self.record(self.a, title=f"Choice {n}", decided_at=f"2026-0{n + 1}-01")
        result = run_hook("session-start", {"cwd": str(self.a)}, self.home)
        lines = result.stdout.splitlines()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(lines[0], "Decision memory for alpha: 7 decisions. Most recent:")
        self.assertEqual(len(lines), 7)
        self.assertIn("Choice 6", lines[1])
        self.assertIn("recall-decisions", lines[-1])
        self.assertIn("capture-decision", lines[-1])

    def test_a_folder_inside_the_projects_checkout_finds_it(self):
        repo = needs_git(self, self.home / "work" / "gamma")
        self.record(repo)
        inner = repo / "src" / "deep"
        inner.mkdir(parents=True)
        self.assertIn("gamma", run_hook("session-start", {"cwd": str(inner)}, self.home).stdout)


class IdentityRuleTests(CliCase):
    """The hook tells the project by the commands' own rule, and shows nothing when that rule finds none."""

    def brief(self, folder) -> str:
        return run_hook("session-start", {"cwd": str(folder)}, self.home).stdout

    def test_a_fork_never_gets_the_upstreams_brief(self):
        upstream = needs_git(self, self.home / "work" / "up", origin="https://example.invalid/team/up.git")
        self.record(upstream, title="Upstream private choice", scope="project")
        fork = self.home / "work" / "fork"
        subprocess.run(["git", "clone", "-q", str(upstream), str(fork)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(fork), "remote", "set-url", "origin", "https://example.invalid/me/up.git"],
                       check=True, capture_output=True)
        self.assertEqual(self.json_of("recall", "--cwd", fork)["items"], [])
        self.assertEqual(self.brief(fork), "")

    def test_a_nested_repository_never_gets_its_parent_folders_brief(self):
        self.record(self.a, title="Parent folder choice")
        nested = needs_git(self, self.a / "vendor" / "lib")
        self.assertIn("alpha", self.brief(self.a))
        self.assertEqual(self.brief(nested), "")

    def test_a_subfolder_of_a_plain_folder_is_not_that_project(self):
        self.record(self.a)
        inner = self.a / "notes"
        inner.mkdir()
        self.assertEqual(self.json_of("recall", "--cwd", inner)["project"], None)
        self.assertEqual(self.brief(inner), "")

    def test_a_checkout_several_projects_could_claim_shows_nothing(self):
        upstream = needs_git(self, self.home / "work" / "up", origin="https://example.invalid/team/up.git")
        self.record(upstream)
        fork = self.home / "work" / "fork"
        subprocess.run(["git", "clone", "-q", str(upstream), str(fork)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(fork), "remote", "set-url", "origin", "https://example.invalid/me/up.git"],
                       check=True, capture_output=True)
        self.record(fork)
        bare = self.home / "elsewhere" / "no-origin"
        subprocess.run(["git", "clone", "-q", str(upstream), str(bare)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(bare), "remote", "remove", "origin"], check=True, capture_output=True)
        self.assertEqual(self.dmem("recall", "--cwd", bare)[0], 1)
        self.assertEqual(self.brief(bare), "")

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
        for n in range(30):
            self.record(repo, title=f"Choice {n}", topics=[f"area-{n}"])
        timings = []
        for _ in range(5):
            start = time.perf_counter()
            self.assertIn("area-1", run_hook("user-prompt", {"cwd": str(repo), "prompt": "area 1"}, self.home).stdout)
            timings.append(time.perf_counter() - start)
        self.assertLess(statistics.median(timings), 0.1)

    def test_slow_git_shows_nothing_within_the_declared_timeout(self):
        repo = needs_git(self, self.home / "work" / "gamma")
        self.record(repo, title="Hidden while git is slow")
        stand_in = self.home / "slow-bin"
        stand_in.mkdir()
        (stand_in / "git").write_text("#!/bin/sh\nsleep 1\nexec \"$REAL_GIT\" \"$@\"\n", encoding="utf-8")
        (stand_in / "git").chmod(0o755)
        real = shutil.which("git")
        assert real is not None
        os.environ["REAL_GIT"] = real
        self.addCleanup(os.environ.pop, "REAL_GIT", None)
        start = time.perf_counter()
        result = run_hook("session-start", {"cwd": str(repo)}, self.home, path=f"{stand_in}{os.pathsep}/usr/bin:/bin")
        self.assertLess(time.perf_counter() - start, 2.5)
        self.assertEqual((result.returncode, result.stdout), (0, ""))


class ScriptRuleTests(unittest.TestCase):
    def test_parses_as_python_3_9(self):
        ast.parse(HOOK.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_the_identity_rule_it_loads_parses_as_python_3_9(self):
        ast.parse(IDENTITY.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_imports_only_the_standard_library_and_never_a_store(self):
        allowed = {"__future__", "json", "os", "re", "subprocess", "sys", "datetime", "pathlib", "typing", "importlib", "time",
                   "collections", "dataclasses"}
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

    def test_declared_timeouts_fit_every_host_and_leave_room_after_the_git_budget(self):
        config = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        budget = float(re.search(r"^GIT_BUDGET = ([\d.]+)", HOOK.read_text(encoding="utf-8"), re.M).group(1))
        for event, groups in config.items():
            for hook in (h for g in groups for h in g["hooks"]):
                self.assertLessEqual(hook["timeout"], 3, event)   # Codex clamps SessionEnd to 3 seconds
                self.assertLessEqual(budget + 1, hook["timeout"], event)
