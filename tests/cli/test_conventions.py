"""cli-conventions spec, at the command level."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from dmem import base
from tests.cli.support import CliCase
from tests.support import call, sample_draft, refer
from dmem.cli import main as cli


class ExitStatusTests(CliCase):
    def test_unknown_subcommand_is_two(self):
        code, _, err = self.dmem("frobnicate")
        self.assertEqual(code, 2)
        self.assertIn("usage", err)

    def test_missing_decision_is_one_line_status_one(self):
        code, out, err = self.dmem("show", "D-ZZZZ", "--cwd", self.a)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.count("\n"), 1)
        self.assertIn("ZZZZ", err)

    def test_non_json_input(self):
        code, _, err = self.dmem("record", "-", "--cwd", self.a, stdin="title: not json")
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", err)
        self.assertNotIn("Traceback", err)


class OutputTests(CliCase):
    def test_json_by_default_and_text_on_request(self):
        self.record(self.a)
        self.record(self.a, title="Second")
        code, out, _ = self.dmem("recall", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["kind"], "recall")
        code, out, _ = self.dmem("recall", "--cwd", self.a, "--format", "text")
        self.assertEqual(len(out.splitlines()), 2)
        self.assertNotIn("{", out)

    def test_export_to_a_file_prints_a_short_confirmation(self):
        self.record(self.a)
        target = self.home / "out.jsonl"
        code, out, _ = self.dmem("export", "--format", "jsonl", "-o", target, "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip().splitlines()[0][:5], "Wrote")
        self.assertEqual(len(target.read_text(encoding="utf-8").splitlines()), 1)


class InitAndStatusTests(CliCase):
    def test_second_init_keeps_data(self):
        self.record(self.a)
        code, out, _ = self.dmem("init", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertIn("Already set up", out)
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a)["items"]), 1)

    def test_dmem_home_override_writes_nothing_elsewhere(self):
        other = Path(tempfile.mkdtemp(prefix="dmem-other-"))
        os.environ["DMEM_HOME"] = str(other)
        self.assertEqual(self.dmem("init", "--cwd", self.a)[0], 0)
        self.assertTrue((other / "dmem.sqlite").exists())
        self.assertTrue((other / "config.json").exists())

    def test_setup_states(self):
        self.assertEqual(self.dmem("status", "--setup", "--cwd", self.a)[1], "ok\n")
        self.record(self.a)
        store = base.db_path()
        for extra in store.parent.glob("dmem.sqlite-*"):
            extra.unlink()
        store.write_bytes(store.read_bytes()[:100] + b"\x00" * 4000)
        self.assertEqual(self.dmem("status", "--setup", "--cwd", self.a)[1], "store-error\n")

    def test_workspace_without_settings(self):
        gamma = self.home / "work" / "gamma"
        gamma.mkdir()
        self.assertEqual(self.dmem("status", "--setup", "--cwd", gamma)[1], "no-workspace\n")
        code, out, err = self.dmem("init", "--cwd", gamma)
        self.assertEqual(code, 0, err)
        self.assertIn("Created project gamma", out)
        self.assertEqual((gamma / ".dmem" / ".gitignore").read_text(encoding="utf-8"), "*\n")
        self.assertEqual(self.dmem("status", "--setup", "--cwd", gamma)[1], "ok\n")
        (gamma / ".dmem" / "config.toml").unlink()
        self.assertEqual(self.dmem("status", "--setup", "--cwd", gamma)[1], "no-workspace\n")

    def test_fresh_machine(self):
        os.environ["DMEM_HOME"] = tempfile.mkdtemp(prefix="dmem-fresh-")
        self.assertEqual(self.dmem("status", "--setup"), (0, "not-initialized\n", ""))

    def test_status_summary(self):
        self.record(self.a)
        self.record(self.b)
        info = self.json_of("status", "--cwd", self.a)
        self.assertEqual((info["decisions"], info["shared_tech_decisions"], info["full_text"]), (1, 0, "fts5"))
        refer(self.a, self.b)
        self.assertEqual(self.json_of("status", "--cwd", self.a)["shared_tech_decisions"], 1)


@unittest.skipUnless(os.name == "posix", "file modes are Unix")
class PrivateFilesTests(CliCase):
    def test_everything_is_the_users_only_under_a_permissive_umask(self):
        self.addCleanup(os.umask, os.umask(0o022))
        self.home.chmod(0o755)
        base.db_path().chmod(0o644)
        self.assertEqual(self.dmem("init", "--cwd", self.a)[0], 0)
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        self.assertEqual(base.db_path().stat().st_mode & 0o777, 0o600)
        os.umask(0o022)
        self.record(self.a)
        self.assertEqual(self.dmem("backup")[0], 0)
        made = [p for p in self.home.rglob("*") if p.name != "dmem.sqlite"]
        wide = [str(p.relative_to(self.home)) for p in made if p.stat().st_mode & 0o077]
        self.assertEqual(wide, [])


class BackupTests(CliCase):
    def test_backup_during_writes_is_consistent(self):
        self.record(self.a)
        child = subprocess.Popen(
            [sys.executable, "-c", "import json, sys; from pathlib import Path; from dmem import operations\n"
             "for n in range(40): operations.record(Path(sys.argv[1]), json.loads(sys.argv[2]))",
             str(self.a), json.dumps(sample_draft())], env={"DMEM_HOME": str(self.home), "PATH": "/usr/bin:/bin"})
        time.sleep(0.3)
        code, out, err = self.dmem("backup")
        child.wait(timeout=120)
        self.assertEqual(code, 0, err)
        (folder,) = list(base.backups_dir().iterdir())
        for path in folder.rglob("*.sqlite"):
            with self.subTest(path=path.name):
                conn = sqlite3.connect(path)
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                conn.close()
        self.assertIn("Backed up", out)

    def test_backup_names_no_decision(self):
        self.record(self.a, title="Alpha secret choice")
        self.record(self.b, title="Beta secret choice")
        code, out, err = self.dmem("backup")
        self.assertEqual(code, 0, err)
        self.assertNotIn("secret", out + err)
        self.assertNotRegex(out + err, r"D-[0-9A-Z]{6}")

    def test_restore_one_project(self):
        first = self.record(self.a)
        self.record(self.b, title="Beta stays")
        self.dmem("backup")
        (folder,) = list(base.backups_dir().iterdir())
        self.json_of("retract", first["id"], "--cwd", self.a)
        self.record(self.b, title="Beta after backup")
        code, out, err = self.dmem("restore", folder, "--project", "alpha", "--cwd", self.a)
        self.assertEqual(code, 0, err)
        self.assertIn("safety backup", out)
        self.assertEqual([i["status"] for i in self.json_of("recall", "--cwd", self.a, "--project", "alpha",
                                                             "--status", "any")["items"]], ["accepted"])
        self.assertEqual(len(self.json_of("recall", "--cwd", self.b)["items"]), 2)
        self.assertEqual(len(list(base.backups_dir().iterdir())), 2)

    def test_unknown_backup_changes_nothing(self):
        code, _, err = self.dmem("restore", self.home / "no-such-backup")
        self.assertEqual(code, 1)
        self.assertIn("no-such-backup", err)

    def test_retention_keeps_ten(self):
        for _ in range(12):
            self.assertEqual(self.dmem("backup")[0], 0)
        self.assertEqual(len(list(base.backups_dir().iterdir())), 10)


class HelpTests(CliCase):
    def test_every_subcommand_answers_help(self):
        for argv in (["--help"], ["init", "--help"], ["status", "--help"], ["record", "--help"], ["edit", "--help"],
                     ["deprecate", "--help"], ["retract", "--help"], ["recall", "--help"], ["show", "--help"],
                     ["trace", "--help"], ["export", "--help"], ["rebuild", "--help"], ["backup", "--help"],
                     ["restore", "--help"], ["project", "--help"], ["project", "list", "--help"],
                     ["project", "show", "--help"], ["project", "set", "--help"]):
            with self.subTest(argv=argv):
                code, out, _ = call(cli.main, *argv)
                self.assertEqual(code, 0)
                self.assertTrue(out.startswith("usage:"))


class BuiltInSearchStatusTests(CliCase):
    def test_status_reports_the_built_in_scorer_without_fts5(self):
        from unittest import mock  # pylint: disable=import-outside-toplevel
        from dmem import schema  # pylint: disable=import-outside-toplevel
        for path in base.home().glob("dmem.sqlite*"):
            path.unlink()
        with mock.patch.object(schema, "fts5_available", return_value=False):
            for folder in (self.a, self.b):
                self.assertEqual(self.dmem("init", "--cwd", folder)[0], 0)
            self.record(self.a)
            self.assertEqual(self.json_of("status", "--cwd", self.a)["full_text"], "built-in")
            self.assertNotIn("built-in", self.dmem("status", "--cwd", self.a, "--format", "text")[1])
            self.assertEqual(len(self.json_of("recall", "--cwd", self.a, "--query", "sync")["items"]), 1)
