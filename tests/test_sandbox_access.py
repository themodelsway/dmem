"""cli-conventions spec, "Sandbox advice": dmem reads the agents' settings, never writes them, and says what to add
when a sandbox may not write the data home or uv's cache."""
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from dmem import sandbox_access
from tests.cli.support import CliCase


class CodexAccessTests(CliCase):
    """`dmem init` and `dmem status` with a Codex settings folder in the test home."""

    def setUp(self) -> None:
        super().setUp()
        self.codex = self.home / "codex"
        self.uv = Path(tempfile.mkdtemp(prefix="dmem-uv-"))     # outside the data home, as uv's cache is
        self.addCleanup(shutil.rmtree, self.uv, True)
        self.claude = self.home / "claude"
        patcher = mock.patch.dict(os.environ, {"CODEX_HOME": str(self.codex), "UV_CACHE_DIR": str(self.uv),
                                               "CLAUDE_CONFIG_DIR": str(self.claude)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("CLAUDECODE", None)
        self.config = self.codex / "config.toml"

    def write(self, text: str) -> None:
        self.codex.mkdir(exist_ok=True)
        self.config.write_text(text, encoding="utf-8")

    def init_text(self) -> str:
        code, out, err = self.dmem("init", "--cwd", self.a)
        self.assertEqual(code, 0, err)
        return out

    def test_no_codex_says_nothing(self):
        self.assertNotIn("Codex", self.init_text())
        self.assertEqual(sandbox_access.codex().state, "absent")

    def test_inside_claude_code_says_nothing(self):
        self.write("")
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
            self.assertNotIn("Codex", self.init_text())

    def test_missing_folders_print_the_table_to_add(self):
        self.write('model = "x"\n')
        out = self.init_text()
        self.assertIn("[sandbox_workspace_write]", out)
        self.assertIn(f'writable_roots = ["{self.home}", "{self.uv}"]', out)
        self.assertEqual(self.config.read_text(encoding="utf-8"), 'model = "x"\n')   # never written

    def test_an_existing_table_gets_only_the_missing_paths(self):
        self.write(f'[sandbox_workspace_write]\nwritable_roots = ["{self.home}"]\n')
        out = self.init_text()
        self.assertIn(f'add "{self.uv}" to writable_roots under [sandbox_workspace_write]', out)
        self.assertNotIn(f'"{self.home}"', out)

    def test_both_allowed_says_nothing(self):
        self.write(f'[sandbox_workspace_write]\nwritable_roots = ["{self.home}", "{self.uv}"]\n')
        self.assertNotIn("Codex", self.init_text())
        self.assertEqual(self.json_of("status", "--cwd", self.a)["codex_sandbox"], {"state": "ok", "missing": []})

    def test_a_leading_tilde_counts_as_the_home_folder(self):
        with mock.patch.object(Path, "home", return_value=self.home):
            self.write(f'[sandbox_workspace_write]\nwritable_roots = ["~/", "{self.uv}"]\n')
            with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
                self.assertEqual(sandbox_access.codex().state, "ok")

    def test_full_access_needs_nothing(self):
        self.write('sandbox_mode = "danger-full-access"\n')
        self.assertEqual(sandbox_access.codex().state, "ok")

    def test_permission_profiles_are_named_not_edited(self):
        self.write('default_permissions = "dev"\n[permissions.dev]\n')
        out = self.init_text()
        self.assertIn("Codex uses permission profiles", out)
        self.assertNotIn("[sandbox_workspace_write]", out)

    def test_an_unreadable_config_still_gives_the_folders(self):
        self.write("this is not toml = = =\n")
        self.assertIn("dmem could not read", self.init_text())

    def test_status_shows_the_same_advice(self):
        self.write("")
        info = self.json_of("status", "--cwd", self.a)
        self.assertEqual(info["codex_sandbox"]["state"], "missing")
        code, out, _ = self.dmem("status", "--format", "text", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertIn("writable_roots = [", out)
        self.assertEqual(json.loads(self.dmem("status", "--cwd", self.a)[1])["codex_sandbox"]["missing"],
                         [str(self.home), str(self.uv)])


class ClaudeSandboxTests(CliCase):
    """Claude Code's sandbox: checked only when a settings file turns it on."""

    def setUp(self) -> None:
        super().setUp()
        self.claude = self.home / "claude"
        self.uv = Path(tempfile.mkdtemp(prefix="dmem-uv-"))
        self.addCleanup(shutil.rmtree, self.uv, True)
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude), "UV_CACHE_DIR": str(self.uv),
                                               "CODEX_HOME": str(self.home / "no-codex")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def settings(self, data: dict, where: Path | None = None) -> None:
        path = where or self.claude / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_sandbox_off_says_nothing(self):
        self.settings({"permissions": {"allow": []}})
        self.assertEqual(sandbox_access.claude(self.a).state, "absent")
        self.assertNotIn("Claude Code", self.dmem("init", "--cwd", self.a)[1])

    def test_sandbox_on_prints_the_allow_write_entry(self):
        self.settings({"sandbox": {"enabled": True}})
        out = self.dmem("init", "--cwd", self.a)[1]
        self.assertIn("Claude Code's sandbox is on", out)
        self.assertIn(json.dumps({"sandbox": {"filesystem": {"allowWrite": [str(self.home), str(self.uv)]}}}), out)
        self.assertEqual(json.loads((self.claude / "settings.json").read_text(encoding="utf-8")),
                         {"sandbox": {"enabled": True}})                     # never written

    def test_allowed_folders_and_added_directories_count(self):
        self.settings({"sandbox": {"enabled": True, "filesystem": {"allowWrite": [f"{self.uv}/**"]}},
                       "permissions": {"additionalDirectories": [str(self.home)]}})
        self.assertEqual(sandbox_access.claude(self.a).state, "ok")

    def test_the_projects_local_settings_turn_it_on(self):
        self.settings({"sandbox": {"enabled": True}}, self.a / ".claude" / "settings.local.json")
        access = sandbox_access.claude(self.a)
        self.assertEqual((access.state, access.missing), ("missing", [str(self.home), str(self.uv)]))
        self.assertEqual(sandbox_access.claude(self.b).state, "absent")

    def test_status_reports_both_agents(self):
        info = self.json_of("status", "--cwd", self.a)
        self.assertEqual(info["claude_sandbox"]["state"], "absent")
        self.assertEqual(info["codex_sandbox"]["state"], "absent")
