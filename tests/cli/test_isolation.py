"""project-isolation spec: no private text crosses projects, and the command line sees only referred projects."""
import json
import os
import random
import shutil
import unittest

from tests.cli.support import CliCase
from tests.support import refer


class NoLeakTests(CliCase):
    """Seeded property test: mixed scopes and sharing across four projects; every viewer command from every project."""

    def setUp(self):
        super().setUp()
        rng = random.Random(11)
        self.folders = {name: self.home / "work" / name for name in ("p1", "p2", "p3", "p4")}
        for folder in self.folders.values():
            folder.mkdir(parents=True, exist_ok=True)
            self.assertEqual(self.dmem("init", "--cwd", folder)[0], 0)
        for folder in self.folders.values():
            refer(folder, *(f for f in self.folders.values() if f != folder))
        for name, folder in self.folders.items():
            for n in range(6):
                scope = rng.choice(["tech", "tech", "project"])
                secret = f"SECRET{name}x{n}" if scope == "project" else f"open{name}x{n}"
                self.record(folder, title=f"{secret} sync choice", why=f"{secret} reason", context=f"{secret} ctx",
                            scope=scope, thread=f"THREAD{name}x{n}", topics=[rng.choice(["area-a/item-a", "area-a", "topic-c"])],
                            problem=f"How should {rng.choice(['workers', 'jobs'])} be synced?")
        self.assertEqual(self.dmem("project", "set", "p4", "sharing", "none", "--cwd", self.folders["p4"])[0], 0)

    def outputs_for(self, viewer):
        folder = self.folders[viewer]
        outs = []
        argvs = [("recall",), ("recall", "--query", "sync"), ("recall", "--topic", "area-a"), ("recall", "--status", "any",
                 "--query", "choice", "--budget", "50"), ("trace", "--topic", "area-a"), ("trace", "--topic", "topic-c"),
                 ("project", "list")]
        argvs += [("recall", "--project", other, "--status", "any") for other in self.folders]
        for argv in argvs:
            code, out, _ = self.dmem(*argv, "--cwd", folder)
            outs.append(out)
            for item in (json.loads(out).get("items", []) if code == 0 and out.startswith("{") else []):
                if "id" in item and str(item.get("id", "")).startswith("D-"):
                    outs.append(self.dmem("show", item["id"], "--cwd", folder)[1])
                    outs.append(self.dmem("trace", item["id"], "--cwd", folder)[1])
        return "\n".join(outs)

    def test_nothing_private_or_from_a_private_project_reaches_another_project(self):
        for viewer in self.folders:
            with self.subTest(viewer=viewer):
                text = self.outputs_for(viewer)
                for other in self.folders:
                    if other == viewer:
                        continue
                    self.assertNotIn(f"SECRET{other}", text)
                    self.assertNotIn(f"THREAD{other}", text)
                if viewer != "p4":
                    self.assertNotIn("openp4", text)            # its name may appear: the viewer's settings name it


class SharedLinkTests(CliCase):
    def test_link_to_a_decision_made_private_later_is_not_shown_and_trace_still_works(self):
        refer(self.b, self.a)
        base_item = self.record(self.a, title="Base choice")
        top = self.record(self.a, title="Choice on top", links=[{"kind": "supersedes", "to": base_item["id"]}])
        self.json_of("edit", base_item["id"], "scope", "project", "--cwd", self.a)
        card = self.json_of("show", top["id"], "--cwd", self.b)["items"][0]
        self.assertNotIn(base_item["id"], json.dumps(card))
        code, out, err = self.dmem("trace", top["id"], "--cwd", self.b)
        self.assertEqual(code, 0, err)
        self.assertNotIn(base_item["id"], out)


class ProjectCommandTests(CliCase):
    def test_list_shows_this_project_and_the_referred_ones_with_why_any_is_left_out(self):
        gamma = self.home / "work" / "gamma"
        gamma.mkdir()
        self.dmem("init", "--cwd", gamma)
        self.record(self.a)
        self.dmem("project", "set", "gamma", "sharing", "none", "--cwd", gamma)
        self.assertEqual([i["name"] for i in self.json_of("project", "list", "--cwd", self.a)["items"]], ["alpha"])
        refer(self.a, self.b, gamma)
        out = self.json_of("project", "list", "--cwd", self.a)
        self.assertEqual([i["name"] for i in out["items"]], ["alpha", "beta"])
        self.assertEqual(out["referred_skipped"], [{"name": "gamma", "reason": "it does not share its decisions"}])
        self.assertIn("dmem ui", out["note"])

    def test_status_project_show_and_export_name_a_referred_project_left_out(self):
        self.record(self.a)
        refer(self.a, self.b)
        self.dmem("project", "set", "beta", "sharing", "none", "--cwd", self.b)
        left = [{"name": "beta", "reason": "it does not share its decisions"}]
        self.assertEqual(self.json_of("status", "--cwd", self.a)["referred_skipped"], left)
        self.assertEqual(self.json_of("project", "show", "alpha", "--cwd", self.a)["referred_skipped"], left)
        code, out, err = self.dmem("export", "--all", "--cwd", self.a)
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertEqual(err.strip(), "Left out referred project beta: it does not share its decisions")
        code, out, _ = self.dmem("status", "--cwd", self.a, "--format", "text")
        self.assertIn("(left out beta: it does not share its decisions)", out)

    def test_a_project_that_is_not_referred_cannot_be_named(self):
        for argv in (("project", "show", "beta"), ("project", "set", "beta", "sharing", "none"),
                     ("recall", "--project", "beta")):
            with self.subTest(command=argv[:2]):
                code, _, err = self.dmem(*argv, "--cwd", self.a)
                self.assertEqual(code, 1)
                self.assertIn("dmem ui", err)

    def test_a_referred_project_is_read_but_never_changed(self):
        from dmem import backup  # pylint: disable=import-outside-toplevel  # after DMEM_HOME is set
        refer(self.a, self.b)
        self.record(self.b, title="Beta choice")
        folder = backup.backup()["path"]
        for argv in (("project", "set", "beta", "sharing", "none"), ("restore", folder, "--project", "beta")):
            with self.subTest(command=argv[0]):
                code, _, err = self.dmem(*argv, "--cwd", self.a)
                self.assertEqual(code, 1)
                self.assertIn("own folder", err)
        (item,) = self.json_of("project", "show", "beta", "--cwd", self.b)["items"]
        self.assertEqual((item["sharing"], item["decisions"]), ("tech", 1))

    def test_a_referred_project_shows_only_the_folder_referred_here(self):
        other = self.home / "work" / "beta-copy"
        other.mkdir()
        self.assertEqual(self.dmem("project", "link", self.b, "--cwd", other)[0], 0)
        self.assertEqual(len(self.json_of("project", "show", "beta", "--cwd", self.b)["items"][0]["folders"]), 2)
        refer(self.a, self.b)
        (item,) = self.json_of("project", "show", "beta", "--cwd", self.a)["items"]
        self.assertEqual([f["path"] for f in item["folders"]], [str(self.b.resolve())])
        listed = {i["name"]: i for i in self.json_of("project", "list", "--cwd", self.a)["items"]}
        self.assertEqual(listed["beta"]["current_path"], str(self.b.resolve()))
        self.assertNotIn("beta-copy", json.dumps(listed))

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "needs a user the file modes apply to")
    def test_a_referred_folder_the_session_cannot_open_is_left_out(self):
        refer(self.a, self.b)
        self.record(self.b, title="Beta shared choice")
        settings = self.b / ".dmem"
        settings.chmod(0)
        self.addCleanup(settings.chmod, 0o700)
        out = self.json_of("recall", "--query", "choice", "--cwd", self.a)
        self.assertNotIn("Beta shared choice", json.dumps(out))
        self.assertEqual(out["referred_skipped"], [{"name": "beta", "reason": "folder not accessible from this session"}])
        code, _, err = self.dmem("recall", "--refer-other-projects", "beta", "--cwd", self.a)
        self.assertEqual(code, 1, err)

    def test_a_folder_that_is_no_project_gets_no_referrals_from_copied_settings(self):
        refer(self.a, self.b)
        self.record(self.b, title="Beta shared choice")
        stray = self.home / "work" / "stray"
        (stray / ".dmem").mkdir(parents=True)
        shutil.copy(self.a / ".dmem" / "config.toml", stray / ".dmem" / "config.toml")
        self.assertIn("Beta shared choice", json.dumps(self.json_of("recall", "--query", "choice", "--cwd", self.a)))
        out = self.json_of("recall", "--query", "choice", "--cwd", stray)
        self.assertEqual((out["project"], out["items"]), (None, []))

    def test_own_only_commands_never_read_the_referrals(self):
        self.record(self.a, title="Alpha choice")
        (self.a / ".dmem" / "config.toml").write_text("[referred-projects\nbroken", encoding="utf-8")
        out = self.json_of("recall", "--query", "choice", "--refer-other-projects", "none", "--cwd", self.a)
        self.assertEqual([i["title"] for i in out["items"]], ["Alpha choice"])
        self.assertEqual(self.dmem("recall", "--query", "choice", "--cwd", self.a)[0], 1)

    def test_show_lists_folders(self):
        self.record(self.a)
        (item,) = self.json_of("project", "show", "alpha", "--cwd", self.a)["items"]
        self.assertEqual((item["sharing"], len(item["folders"])), ("tech", 1))
        self.assertTrue(item["folders"][0]["current"])
