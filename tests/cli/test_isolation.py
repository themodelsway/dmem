"""project-isolation spec: which files a command opens, and that no private text crosses projects."""
import json
import random

from dmem import base
from tests.cli.support import CliCase
from tests.support import opened_files, refer


class FileAccessTests(CliCase):
    def setUp(self):
        super().setUp()
        self.c = self.home / "work" / "gamma"
        self.c.mkdir()
        self.ids = {folder: self.record(folder, title=f"Choice in {folder.name}") for folder in (self.a, self.b, self.c)}
        self.stores = {p.name: p / "store.sqlite" for p in base.projects_dir().iterdir()}

    def opened_project_stores(self, *argv):
        with opened_files() as seen:
            code, _, err = self.dmem(*argv)
        self.assertEqual(code, 0, err)
        return {p for p in seen if p.startswith(str(base.projects_dir()))}

    def test_viewer_commands_open_only_their_own_project_store(self):
        refer(self.b, self.a)
        own = self.ids[self.b]
        commands = [("recall", "--cwd", self.b), ("recall", "--query", "choice", "--cwd", self.b),
                    ("recall", "--project", "alpha", "--cwd", self.b), ("show", own["id"], "--cwd", self.b),
                    ("trace", own["id"], "--cwd", self.b), ("trace", "--topic", "area-a", "--cwd", self.b), ("topics", "--cwd", self.b),
                    ("show", own["id"], self.ids[self.a]["id"], "--cwd", self.b),
                    ("export", "--format", "jsonl", "-o", self.home / "b.jsonl", "--cwd", self.b),
                    ("check", "-", "--cwd", self.b), ("record", "-", "--cwd", self.b)]
        mine = None
        for argv in commands:
            with self.subTest(command=argv[0]):
                stdin = json.dumps({"title": "x", "problem": "p?", "decision": "d", "why": "w", "context": "c", "decided_by": "user",
                                    "topics": ["t"]}) if argv[0] in ("record", "check") else None
                with opened_files() as seen:
                    code, _, err = self.dmem(*argv, stdin=stdin)
                self.assertEqual(code, 0, err)
                touched = {p for p in seen if p.startswith(str(base.projects_dir()))}
                mine = mine or touched
                self.assertEqual(len(touched), 1, touched)
                self.assertEqual(touched, mine)

    def test_owner_export_reads_every_store(self):
        touched = self.opened_project_stores("export", "--all", "-o", self.home / "all.jsonl")
        self.assertEqual(len(touched), 3)


class NoLeakTests(CliCase):
    """Seeded property test: mixed scopes and sharing across four projects; every viewer command from every project."""

    def setUp(self):
        super().setUp()
        rng = random.Random(11)
        self.folders = {name: self.home / "work" / name for name in ("p1", "p2", "p3", "p4")}
        for folder in self.folders.values():
            folder.mkdir(parents=True, exist_ok=True)
        for name, folder in self.folders.items():
            for n in range(6):
                scope = rng.choice(["tech", "tech", "project"])
                secret = f"SECRET{name}x{n}" if scope == "project" else f"open{name}x{n}"
                self.record(folder, title=f"{secret} sync choice", why=f"{secret} reason", context=f"{secret} ctx",
                            scope=scope, thread=f"THREAD{name}x{n}", topics=[rng.choice(["area-a/item-a", "area-a", "topic-c"])],
                            problem=f"How should {rng.choice(['workers', 'jobs'])} be synced?")
        self.assertEqual(self.dmem("project", "set", "p4", "sharing", "none")[0], 0)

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
                    self.assertNotIn("openp4", text)
                    self.assertNotIn('"p4"', text)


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
    def test_private_project_hidden_without_all(self):
        self.record(self.a)
        self.record(self.b)
        self.dmem("project", "set", "beta", "sharing", "none")
        names = [i["name"] for i in self.json_of("project", "list", "--cwd", self.a)["items"]]
        self.assertEqual(names, ["alpha"])
        names = sorted(i["name"] for i in self.json_of("project", "list", "--all", "--cwd", self.a)["items"])
        self.assertEqual(names, ["alpha", "beta"])

    def test_ambiguous_name(self):
        one, two = self.home / "x" / "app", self.home / "y" / "app"
        one.mkdir(parents=True), two.mkdir(parents=True)
        self.record(one)
        self.record(two)
        code, _, err = self.dmem("recall", "--project", "app", "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertEqual(err.count("P-"), 2)

    def test_show_lists_paths(self):
        self.record(self.a)
        (item,) = self.json_of("project", "show", "alpha", "--cwd", self.a)["items"]
        self.assertEqual((item["strength"], item["sharing"], len(item["paths"])), ("weak", "tech", 1))
        self.assertTrue(item["paths"][0]["current"])
