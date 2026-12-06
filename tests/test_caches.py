"""session-hooks spec: the caches `dmem` writes for the hooks (`dmem/caches.py`)."""
import json
from unittest import mock

from dmem import caches
from tests.cli.support import CliCase
from tests.hooks.support import run_hook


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

    def test_index_lists_projects_paths_and_shared_topics(self):
        self.record(self.a)
        self.record(self.b, topics=["area-b"])
        index = read(caches.cache_dir() / "index.json")
        names = {p["name"]: p for p in index["projects"].values()}
        self.assertEqual(set(names), {"alpha", "beta"})
        self.assertTrue(names["beta"]["paths"][0].endswith("beta"))
        self.assertEqual(sum(index["shared_topics"]["area-b"].values()), 1)

    def test_private_decision_stays_out_of_every_cache_for_another_project(self):
        self.record(self.a)
        self.record(self.b, topics=["area-c"], scope="project", title="Private beta plan")
        self.json_of("recall", "--cwd", self.a)
        index_text = (caches.cache_dir() / "index.json").read_text(encoding="utf-8")
        brief_text = caches.brief_path(self.project_id(self.a)).read_text(encoding="utf-8")
        for text in (index_text, brief_text):
            self.assertNotIn("area-c", text)
            self.assertNotIn("Private beta plan", text)

    def test_unshared_project_leaves_the_shared_topics(self):
        self.record(self.b, topics=["area-b"])
        self.assertEqual(self.dmem("project", "set", "beta", "sharing", "none")[0], 0)
        index = read(caches.cache_dir() / "index.json")
        self.assertNotIn("area-b", index["shared_topics"])
        self.assertEqual({p["name"]: p["sharing"] for p in index["projects"].values()}["beta"], "none")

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

    def test_sharing_off_hides_the_hints_even_when_the_cache_cannot_be_written(self):
        self.record(self.a)
        self.record(self.b, topics=["caching"])
        self.json_of("recall", "--cwd", self.a)
        prompt = {"cwd": str(self.a), "prompt": "add caching for lookups"}
        self.assertIn("caching", run_hook("user-prompt", prompt, self.home).stdout)
        with mock.patch.object(caches, "_write", side_effect=OSError("disk full")):
            self.assertEqual(self.dmem("project", "set", "beta", "sharing", "none")[0], 0)
        self.assertEqual(run_hook("user-prompt", prompt, self.home).stdout, "")

    def test_an_older_snapshot_never_replaces_a_newer_index(self):
        self.record(self.a)
        path = caches.cache_dir() / "index.json"
        newer = {**read(path), "registry_seq": 10_000, "marker": "newer"}
        path.write_text(json.dumps(newer), encoding="utf-8")
        self.json_of("recall", "--cwd", self.a)
        self.assertEqual(read(path).get("marker"), "newer")
