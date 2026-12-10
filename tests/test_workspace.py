"""project-isolation spec: a workspace's referred projects (`dmem/workspace.py`) and how reads use them."""
import json
import os

from tests.cli.support import CliCase
from tests.support import refer


class ReferralTests(CliCase):
    def setUp(self):
        super().setUp()
        self.record(self.a, title="Alpha sync")
        self.record(self.b, title="Beta sync")

    def others(self, *argv):
        out = self.json_of("recall", "--cwd", self.a, "--topic", "area-a", *argv)
        return [i["title"] for i in out["items"] if i["origin"] == "other-project"], out

    def test_another_project_is_invisible_until_referred(self):
        self.assertEqual(self.others()[0], [])
        refer(self.a, self.b)
        self.assertEqual(self.others()[0], ["Beta sync"])

    def test_naming_no_referred_project(self):
        refer(self.a, self.b)
        self.assertEqual(self.others("--refer-other-projects", "none")[0], [])
        self.assertEqual(self.others("--refer-other-projects", "beta")[0], ["Beta sync"])

    def test_a_name_not_in_the_settings_is_refused(self):
        code, _, err = self.dmem("recall", "--cwd", self.a, "--refer-other-projects", "gamma")
        self.assertEqual(code, 1)
        self.assertIn("gamma is not in [referred-projects]", err)

    def test_recall_of_an_unreferred_project_is_refused(self):
        code, _, err = self.dmem("recall", "--cwd", self.a, "--project", "beta")
        self.assertEqual(code, 1)
        self.assertIn("not visible here", err)

    def test_a_folder_this_session_cannot_open_is_left_out_and_named(self):
        if os.geteuid() == 0:
            self.skipTest("root can open any folder")
        refer(self.a, self.b)
        self.b.chmod(0)
        self.addCleanup(self.b.chmod, 0o755)
        titles, out = self.others()
        self.assertEqual(titles, [])
        self.assertEqual(out["referred_skipped"], [{"name": "beta", "reason": "folder not accessible from this session"}])
        code, _, err = self.dmem("recall", "--cwd", self.a, "--refer-other-projects", "beta")
        self.assertEqual(code, 1)
        self.assertIn("beta cannot be referred now: folder not accessible", err)

    def test_a_project_that_stopped_sharing_is_left_out(self):
        refer(self.a, self.b)
        self.assertEqual(self.dmem("project", "set", "beta", "sharing", "none")[0], 0)
        titles, out = self.others()
        self.assertEqual(titles, [])
        self.assertEqual(out["referred_skipped"][0]["reason"], "it does not share its decisions")

    def test_every_read_command_follows_the_referral(self):
        beta = self.json_of("recall", "--cwd", self.b)["items"][0]
        self.assertEqual(self.dmem("show", beta["id"], "--cwd", self.a)[0], 1)
        self.assertNotIn("area-a", json.dumps([t for t in self.json_of("topics", "--cwd", self.a)["topics"]
                                              if t["count"] > 1]))
        draft = json.dumps({"title": "Sync", "problem": "How should records sync between nodes?"})
        self.assertEqual([i["origin"] for i in self.json_of("check", "-", "--cwd", self.a, stdin=draft)["items"]],
                         ["this-project"])
        refer(self.a, self.b)
        self.assertEqual(self.json_of("show", beta["id"], "--cwd", self.a)["items"][0]["origin"], "other-project")
        self.assertEqual([i["origin"] for i in self.json_of("check", "-", "--cwd", self.a, stdin=draft)["items"]],
                         ["this-project", "other-project"])

    def test_broken_settings_are_named(self):
        (self.a / ".dmem" / "config.toml").write_text("[referred-projects\n", encoding="utf-8")
        code, _, err = self.dmem("recall", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("config.toml cannot be read", err)


class InitTests(CliCase):
    def settings(self, folder):
        return (folder / ".dmem" / "config.toml").read_text(encoding="utf-8")

    def test_init_refers_every_sharing_project_it_can_open(self):
        gamma = self.home / "work" / "gamma"
        gamma.mkdir()
        for folder in (self.b, gamma):
            self.record(folder)
        self.assertEqual(self.dmem("project", "set", "gamma", "sharing", "none")[0], 0)
        workspace = self.home / "work" / "delta"
        workspace.mkdir()
        code, out, err = self.dmem("init", "--cwd", workspace)
        self.assertEqual(code, 0, err)
        self.assertIn("Referred 1 other project(s) for this workspace: beta.", out)
        self.assertIn('"beta" = ', self.settings(workspace))
        self.assertNotIn("gamma", self.settings(workspace))
        self.assertEqual((workspace / ".dmem" / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_init_leaves_a_folder_it_cannot_open_out(self):
        if os.geteuid() == 0:
            self.skipTest("root can open any folder")
        self.record(self.b)
        self.b.chmod(0)
        self.addCleanup(self.b.chmod, 0o755)
        workspace = self.home / "work" / "delta"
        workspace.mkdir()
        self.assertEqual(self.dmem("init", "--cwd", workspace)[0], 0)
        self.assertNotIn("beta", self.settings(workspace))

    def test_init_never_changes_existing_settings(self):
        refer(self.a, self.b)
        before = self.settings(self.a)
        code, out, _ = self.dmem("init", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertIn("nothing changed", out)
        self.assertEqual(self.settings(self.a), before)

    def test_init_writes_no_settings_into_the_data_home(self):
        parent = self.home / "user"
        parent.mkdir()
        os.environ["DMEM_HOME"] = str(parent / ".dmem")          # put back by HomeCase
        code, out, err = self.dmem("init", "--cwd", parent)
        self.assertEqual(code, 0, err)
        self.assertIn("holds the data home", out)
        self.assertFalse((parent / ".dmem" / "config.toml").exists())
