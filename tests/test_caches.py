"""session-hooks spec: the caches `dmem` writes for the hooks (`dmem/caches.py`)."""
import json

from dmem import caches
from tests.cli.support import CliCase


def read(path):
    """A cache file, parsed."""
    return json.loads(path.read_text(encoding="utf-8"))


class CacheTests(CliCase):
    def project_id(self, folder):
        return self.json_of("recall", "--cwd", folder)["project"]["id"]

    def test_record_updates_the_brief(self):
        self.record(self.a, title="First choice", decided_at="2026-10-01")
        item = self.record(self.a, title="Second choice", decided_at="2026-11-01")
        brief = read(caches.brief_path(self.project_id(self.a)))
        self.assertEqual((brief["name"], brief["count"]), ("alpha", 2))
        self.assertTrue(brief["lines"][0].startswith(item["short"]))
        self.assertIn("Second choice", brief["lines"][0])
        self.assertEqual(brief["topics"]["area-a/item-a"]["count"], 2)

    def test_index_lists_the_bound_folders_but_no_decisions_or_names(self):
        self.record(self.a)
        self.record(self.b, topics=["area-b"], title="Beta choice")
        index = read(caches.cache_dir() / "index.json")
        folders = {path.rsplit("/", 1)[-1]: pid for path, pid in index["folders"].items()}
        self.assertEqual(folders, {"alpha": self.project_id(self.a), "beta": self.project_id(self.b)})
        self.assertNotIn("area-b", json.dumps(index))
        self.assertNotIn("Beta choice", json.dumps(index))

    def test_private_decision_stays_out_of_every_cache_for_another_project(self):
        self.record(self.a)
        self.record(self.b, topics=["area-c"], scope="project", title="Private beta plan")
        self.json_of("recall", "--cwd", self.a)
        index_text = (caches.cache_dir() / "index.json").read_text(encoding="utf-8")
        brief_text = caches.brief_path(self.project_id(self.a)).read_text(encoding="utf-8")
        for text in (index_text, brief_text):
            self.assertNotIn("area-c", text)
            self.assertNotIn("Private beta plan", text)

    def test_retract_leaves_the_brief(self):
        item = self.record(self.a)
        self.assertEqual(self.dmem("retract", item["short"], "--cwd", self.a)[0], 0)
        brief = read(caches.brief_path(self.project_id(self.a)))
        self.assertEqual((brief["count"], brief["lines"], brief["topics"]), (0, [], {}))

    def test_rebuild_clears_and_the_next_command_refills(self):
        self.record(self.a)
        self.assertEqual(self.dmem("rebuild", "--all")[0], 0)
        self.assertFalse((caches.cache_dir() / "index.json").exists())
        self.json_of("recall", "--cwd", self.a)
        self.assertTrue(caches.brief_path(self.project_id(self.a)).exists())

    def test_a_failed_cache_write_never_fails_the_command(self):
        caches.cache_dir().parent.mkdir(parents=True, exist_ok=True)
        caches.clear()
        caches.cache_dir().write_text("not a folder", encoding="utf-8")
        self.record(self.a)
        self.assertEqual(self.dmem("recall", "--cwd", self.a)[0], 0)

    def test_an_older_snapshot_never_replaces_a_newer_index(self):
        self.record(self.a)
        path = caches.cache_dir() / "index.json"
        newer = {**read(path), "seq": 10_000, "marker": "newer"}
        path.write_text(json.dumps(newer), encoding="utf-8")
        self.json_of("recall", "--cwd", self.a)
        self.assertEqual(read(path).get("marker"), "newer")
