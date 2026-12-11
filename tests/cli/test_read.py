"""decision-recall spec, at the command level."""
import json
from unittest import mock

from dmem import render, search
from tests.cli.support import CliCase
from tests.support import fixed_time, refer

ENSURE = "No business or project-specific details from other projects are merged into this project or your memory."
DIRECTION = "only for tech and reasoning reference"


class ContractStringTests(CliCase):
    def test_exact_strings(self):
        self.assertEqual((render.ENSURE, render.DIRECTION_OF_USE), (ENSURE, DIRECTION))

    def test_this_project_only_has_no_labels(self):
        self.record(self.a)
        out = self.json_of("recall", "--cwd", self.a, "--topic", "area-a")
        self.assertEqual(list(out)[:3], ["dmem", "kind", "project"])
        self.assertEqual((out["dmem"], out["kind"], out["more"]), (1, "recall", None))
        self.assertNotIn("ensure", out)
        (item,) = out["items"]
        self.assertEqual(item["origin"], "this-project")
        self.assertNotIn("direction_of_use", item)
        self.assertNotIn("project", item)

    def test_other_project_items_are_labelled_and_ensure_appears_once(self):
        refer(self.a, self.b)
        self.record(self.a)
        self.record(self.b, title="Beta sync choice")
        out = self.json_of("recall", "--cwd", self.a, "--topic", "area-a")
        self.assertEqual(out["ensure"], ENSURE)
        other = [i for i in out["items"] if i["origin"] == "other-project"]
        mine = [i for i in out["items"] if i["origin"] == "this-project"]
        self.assertEqual((len(other), len(mine)), (1, 1))
        self.assertEqual((other[0]["project"], other[0]["direction_of_use"]), ("beta", DIRECTION))
        self.assertNotIn("direction_of_use", mine[0])
        self.assertEqual(json.dumps(out).count('"ensure"'), 1)

    def test_text_form(self):
        refer(self.a, self.b)
        self.record(self.a)
        self.record(self.b, title="Beta sync choice")
        code, out, _ = self.dmem("recall", "--cwd", self.a, "--topic", "area-a/item-a", "--format", "text")
        lines = out.splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], ENSURE)
        self.assertTrue(any(line.endswith("(reference only: beta)") for line in lines))

    def test_listing_line_shape(self):
        with fixed_time("2026-11-27T10:00:00+00:00"):
            self.record(self.a, decided_at="2026-11-27")
        code, out, _ = self.dmem("recall", "--cwd", self.a, "--format", "text")
        self.assertRegex(out.strip(), r"^D-[0-9A-Z]{4,} 2026-11-27 a\+u \[area-a/item-a\] Option A for sync$")
        del code


class FilterTests(CliCase):
    def test_topic_and_since(self):
        self.record(self.a, decided_at="2026-10-01", title="Old")
        self.record(self.a, decided_at="2026-11-05", title="New")
        self.record(self.a, decided_at="2026-11-06", title="Other topic", topics=["cost"])
        titles = [i["title"] for i in self.json_of("recall", "--cwd", self.a, "--topic", "area-a", "--since", "2026-11")["items"]]
        self.assertEqual(titles, ["New"])

    def test_month_precision_overlaps_a_range(self):
        self.record(self.a, decided_at="2026-10", title="October")
        out = self.json_of("recall", "--cwd", self.a, "--since", "2026-10-15")
        self.assertEqual([i["title"] for i in out["items"]], ["October"])

    def test_as_of(self):
        old = self.record(self.a, decided_at="2026-01-10", title="Stance in March")
        self.record(self.a, decided_at="2026-06-01", title="Replacement", links=[{"kind": "supersedes", "to": old["id"]}])
        titles = [i["title"] for i in self.json_of("recall", "--cwd", self.a, "--as-of", "2026-03-15")["items"]]
        self.assertEqual(titles, ["Stance in March"])

    def test_current_project_ranks_first(self):
        refer(self.a, self.b)
        self.record(self.b, title="Queue choice", decided_at="2026-11-01")
        self.record(self.a, title="Queue choice", decided_at="2026-11-01")
        items = self.json_of("recall", "--cwd", self.a, "--query", "sync")["items"]
        self.assertEqual([i["origin"] for i in items], ["this-project", "other-project"])

    def test_paging_gives_the_next_command(self):
        for n in range(22):
            self.record(self.a, title=f"Choice {n}")
        out = self.json_of("recall", "--cwd", self.a, "--topic", "area-a/item-a")
        self.assertEqual(len(out["items"]), 10)
        self.assertIn("dmem recall --topic area-a/item-a", out["more"])
        self.assertTrue(out["more"].endswith("--page 2"))
        code, text, _ = self.dmem("recall", "--cwd", self.a, "--topic", "area-a/item-a", "--format", "text")
        self.assertTrue(text.strip().splitlines()[-1].startswith("(+12 more: dmem recall --topic area-a/item-a"))
        del code

    def test_naming_another_project_reads_its_commons_entries_only(self):
        refer(self.a, self.b)
        self.record(self.b, title="Beta tech")
        self.record(self.b, title="Beta pricing", scope="project")
        items = self.json_of("recall", "--cwd", self.a, "--project", "beta")["items"]
        self.assertEqual([(i["title"], i["origin"]) for i in items], [("Beta tech", "other-project")])

    def test_show_of_another_projects_private_id(self):
        private = self.record(self.b, title="Beta pricing", scope="project")
        code, _, err = self.dmem("show", private["id"], "--cwd", self.a)
        self.assertEqual(code, 1)
        self.assertIn("is visible here", err)


class RecentCapTests(CliCase):
    def setUp(self):
        super().setUp()
        for day in (1, 2, 3):
            self.record(self.a, title=f"Queue choice {day}", decided_at=f"2026-11-0{day}")

    def test_recall_says_when_only_the_newest_matches_were_scored(self):
        with mock.patch.object(search, "RECENT_LIMIT", 2):
            out = self.json_of("recall", "--cwd", self.a, "--query", "queue")
        self.assertEqual(sorted(i["title"] for i in out["items"]), ["Queue choice 2", "Queue choice 3"])
        self.assertEqual(out["note"], render.RECENT_NOTE.format(limit=2))
        with mock.patch.object(search, "RECENT_LIMIT", 3):
            self.assertNotIn("note", self.json_of("recall", "--cwd", self.a, "--query", "queue"))

    def test_check_is_never_capped(self):
        draft = {"title": "Queue choice", "problem": "How should the queue run?", "decision": "Queue it"}
        with mock.patch.object(search, "RECENT_LIMIT", 1):
            out = self.json_of("check", "-", "--cwd", self.a, stdin=json.dumps(draft))
        self.assertEqual(len([i for i in out["items"] if i["title"].startswith("Queue choice")]), 3)


class TraceTests(CliCase):
    def test_supersedes_chain(self):
        a = self.record(self.a, title="A", decided_at="2026-01-01")
        b = self.record(self.a, title="B", decided_at="2026-02-01", links=[{"kind": "supersedes", "to": a["id"]}])
        c = self.record(self.a, title="C", decided_at="2026-03-01", links=[{"kind": "supersedes", "to": b["id"]}])
        out = self.json_of("trace", c["short"], "--cwd", self.a)
        self.assertEqual(out["items"][0]["title"], "C")
        self.assertEqual([i["title"] for i in out["sections"]["supersedes"]], ["B", "A"])
        back = self.json_of("trace", a["id"], "--cwd", self.a)
        self.assertEqual([i["title"] for i in back["sections"]["superseded_by"]], ["B", "C"])

    def test_same_problem_elsewhere(self):
        refer(self.a, self.b)
        mine = self.record(self.a)
        self.record(self.b, title="Beta answer")
        out = self.json_of("trace", mine["id"], "--cwd", self.a)
        (other,) = out["sections"]["same_problem_elsewhere"]
        self.assertEqual((other["title"], other["direction_of_use"]), ("Beta answer", DIRECTION))
        self.assertEqual(out["ensure"], ENSURE)

    def test_first_context_in_this_project(self):
        self.record(self.a, title="First", decided_at="2026-01-01", topics=["area-a/item-b"], thread="auth-setup")
        self.record(self.a, title="Later", decided_at="2026-02-01", topics=["area-a/item-b"])
        out = self.json_of("trace", "--topic", "area-a/item-b", "--cwd", self.a)
        self.assertEqual((out["first"]["context"], out["first"]["item"]["title"]), ("auth-setup", "First"))
        self.assertEqual([i["title"] for i in out["items"]], ["Later"])

    def test_first_context_in_another_project_names_only_the_project(self):
        refer(self.a, self.b)
        self.record(self.b, title="Beta first", decided_at="2026-01-01", topics=["area-a/item-b"], thread="secret-thread")
        self.record(self.a, title="Alpha later", decided_at="2026-02-01", topics=["area-a/item-b"])
        out = self.json_of("trace", "--topic", "area-a/item-b", "--cwd", self.a)
        self.assertEqual(out["first"]["project"], "beta")
        self.assertNotIn("context", out["first"])
        self.assertEqual(out["first"]["item"]["direction_of_use"], DIRECTION)
        self.assertNotIn("secret-thread", json.dumps(out))

    def test_needs_id_or_topic(self):
        self.assertEqual(self.dmem("trace", "--cwd", self.a)[0], 2)


class ExportTests(CliCase):
    def test_all_adds_only_the_shared_decisions_of_the_referred_projects(self):
        self.record(self.a)
        self.record(self.b, scope="project", title="Private beta")
        self.record(self.b, title="Two")
        gamma = self.home / "work" / "gamma"
        gamma.mkdir()
        self.dmem("init", "--cwd", gamma)
        self.record(gamma, title="Gamma, not referred")
        refer(self.a, self.b)
        target = self.home / "all.jsonl"
        self.assertEqual(self.dmem("export", "--all", "--format", "jsonl", "-o", target, "--cwd", self.a)[0], 0)
        rows = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(sorted(r["title"] for r in rows), ["Option A for sync", "Two"])

    def test_adr_files_link_supersedes(self):
        old = self.record(self.a, title="Old choice", decided_at="2026-01-01")
        self.record(self.a, title="New choice", decided_at="2026-02-01", links=[{"kind": "supersedes", "to": old["id"]}],
                    consequences="Simpler.", rejected=["Keep old"])
        folder = self.home / "adr"
        self.assertEqual(self.dmem("export", "--format", "adr", "-o", folder, "--cwd", self.a)[0], 0)
        files = sorted(p.name for p in folder.iterdir())
        self.assertEqual(files, ["0001-old-choice.md", "0002-new-choice.md"])
        new = (folder / files[1]).read_text(encoding="utf-8")
        self.assertIn("- Supersedes: [", new)
        self.assertIn("(0001-old-choice.md)", new)
        self.assertIn("## Consequences", new)
        self.assertIn("## Alternatives considered", new)
        self.assertIn("(0002-new-choice.md)", (folder / files[0]).read_text(encoding="utf-8"))


class ShowManyTests(CliCase):
    def test_two_ids_in_the_order_given(self):
        first = self.record(self.a, title="First")
        second = self.record(self.a, title="Second")
        out = self.json_of("show", second["short"], first["short"], "--cwd", self.a)
        self.assertEqual([i["title"] for i in out["items"]], ["Second", "First"])
        self.assertIn("context", out["items"][0])

    def test_one_unknown_id_shows_nothing(self):
        first = self.record(self.a)
        code, out, err = self.dmem("show", first["short"], "ZZZZ", "QQQQ", "--cwd", self.a)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(len([line for line in err.splitlines() if "ZZZZ" in line or "QQQQ" in line]), 2)

    def test_history_for_each(self):
        first = self.record(self.a, title="First")
        second = self.record(self.a, title="Second")
        self.assertEqual(self.dmem("edit", first["short"], "why", "A clearer reason.", "--cwd", self.a)[0], 0)
        out = self.json_of("show", first["short"], second["short"], "--history", "--cwd", self.a)
        self.assertTrue(all("history" in i for i in out["items"]))


class TopicsTests(CliCase):
    def test_own_and_shared_topics_with_counts(self):
        refer(self.a, self.b)
        self.record(self.a, topics=["area-a/item-a"])
        self.record(self.a, topics=["area-a/item-a", "area-d"])
        self.record(self.b, topics=["area-b"])
        out = self.json_of("topics", "--cwd", self.a)
        self.assertEqual(out["topics"], [{"topic": "area-a/item-a", "count": 2}, {"topic": "area-b", "count": 1},
                                         {"topic": "area-d", "count": 1}])

    def test_other_projects_private_topic_is_not_listed(self):
        self.record(self.a)
        self.record(self.b, topics=["area-c"], scope="project")
        keys = [t["topic"] for t in self.json_of("topics", "--cwd", self.a)["topics"]]
        self.assertNotIn("area-c", keys)

    def test_unshared_projects_topics_are_not_listed(self):
        self.record(self.a)
        self.record(self.b, topics=["area-b"])
        refer(self.a, self.b)
        self.assertEqual(self.dmem("project", "set", "beta", "sharing", "none", "--cwd", self.b)[0], 0)
        keys = [t["topic"] for t in self.json_of("topics", "--cwd", self.a)["topics"]]
        self.assertNotIn("area-b", keys)

    def test_prefix_and_retracted(self):
        kept = self.record(self.a, topics=["area-a/item-a"])
        self.record(self.a, topics=["area-ab"])
        gone = self.record(self.a, topics=["area-a/item-b"])
        self.assertEqual(self.dmem("retract", gone["short"], "--cwd", self.a)[0], 0)
        out = self.json_of("topics", "--prefix", "area-a", "--cwd", self.a)
        self.assertEqual(out["topics"], [{"topic": "area-a/item-a", "count": 1}])
        del kept

    def test_text_form(self):
        self.record(self.a)
        code, out, _ = self.dmem("topics", "--cwd", self.a, "--format", "text")
        self.assertEqual((code, out), (0, "area-a/item-a (1)\n"))
