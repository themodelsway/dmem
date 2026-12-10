"""The command-line contract (cli-conventions spec): entry point, help, inert imports, JSON by default, hidden home."""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from tests.support import PACKAGE_ROOT, PLUGIN_ROOT, sample_draft

MODULES = sorted("dmem." + ".".join(p.relative_to(PACKAGE_ROOT).with_suffix("").parts)
                 for p in PACKAGE_ROOT.rglob("*.py") if p.name != "__init__.py")


def run(argv, env, stdin=None, cwd=None):
    return subprocess.run([sys.executable, "-m", "dmem.cli.main", *argv], env=env, input=stdin, cwd=cwd,
                          capture_output=True, text=True, check=False, timeout=120)


class EntryPointTests(unittest.TestCase):
    def test_one_command_named_dmem(self):
        scripts = tomllib.loads((PLUGIN_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
        self.assertEqual(scripts, {"dmem": "dmem.cli.main:main"})
        self.assertTrue(callable(importlib.import_module("dmem.cli.main").main))

    def test_module_answers_help(self):
        done = run(["--help"], os.environ.copy())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.startswith("usage: dmem"))


class InertImportTests(unittest.TestCase):
    def test_importing_every_module_writes_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "DMEM_HOME": home}
            code = "import importlib, sys\nfor m in sys.argv[1:]: importlib.import_module(m)"
            done = subprocess.run([sys.executable, "-c", code, *MODULES], env=env, capture_output=True, text=True,
                                  check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(list(Path(home).iterdir()), [])

    def test_the_check_would_catch_a_module_that_writes(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run([sys.executable, "-c", f"open({os.path.join(home, 'x')!r}, 'w').close()"], check=True)
            self.assertNotEqual(list(Path(home).iterdir()), [])


class OutputContractTests(unittest.TestCase):
    """Run the real command in a fake home folder, so a leak of the home path would be visible."""

    def setUp(self):
        self.fake_home = Path(tempfile.mkdtemp(prefix="dmem-fakehome-")).resolve()
        self.env = {**os.environ, "HOME": str(self.fake_home), "DMEM_HOME": str(self.fake_home / ".dmem")}
        self.project = self.fake_home / "work" / "alpha"
        self.project.mkdir(parents=True)
        self.assertEqual(run(["init", "--cwd", str(self.project)], self.env).returncode, 0)
        done = run(["record", "-", "--cwd", str(self.project)], self.env, json.dumps(sample_draft()))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.short = json.loads(done.stdout)["items"][0]["short"]

    def test_read_commands_print_valid_json_by_default(self):
        for argv in (["recall"], ["show", self.short], ["trace", self.short], ["status"], ["project", "list"],
                     ["project", "show", "alpha"]):
            with self.subTest(argv=argv):
                done = run([*argv, "--cwd", str(self.project)], self.env)
                self.assertEqual(done.returncode, 0, done.stderr)
                json.loads(done.stdout)

    def test_no_output_shows_the_home_folder(self):
        outputs = [run(argv, self.env) for argv in (["init", "--cwd", str(self.project)], ["status", "--cwd", str(self.project)],
                                                     ["project", "list", "--cwd", str(self.project)],
                                                     ["show", "ZZZZ", "--cwd", str(self.project)])]
        for done in outputs:
            with self.subTest(out=done.stdout[:60]):
                self.assertNotIn(str(self.fake_home), done.stdout + done.stderr)
        self.assertIn("~/.dmem", outputs[1].stdout)

    def test_stdin_dash_and_exit_codes(self):
        self.assertEqual(run(["record", "-", "--cwd", str(self.project)], self.env, "not json").returncode, 1)
        self.assertEqual(run(["recall", "--budget", "0"], self.env).returncode, 2)
        self.assertEqual(run(["show", "ZZZZ", "--cwd", str(self.project)], self.env).returncode, 1)
