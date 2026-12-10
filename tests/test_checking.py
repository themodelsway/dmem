"""decision-check spec: `dmem check` and the scores behind it (`dmem/checking.py`)."""
import json
import unittest

from dmem import checking
from dmem.base import ToolError
from tests.cli.support import CliCase
from tests.support import refer, sample_draft

SAME_PROBLEM_OTHER_ANSWER = {"title": "Option B for sync: push from one server",
                             "problem": "How should records sync between nodes?",
                             "decision": "Use option B: a server pushes changes.", "topics": ["area-a/item-a"]}


class ScoreTests(unittest.TestCase):
    def test_topic_overlap_weights(self):
        self.assertEqual(checking.topic_overlap(["area-a/item-a"], ["area-a/item-a"]), 1.0)
        self.assertEqual(checking.topic_overlap([], ["area-a"]), 0.0)
        # {area-a: .5, area-a/item-a: 1} against {area-a: .5, area-a/item-b: 1}: shared .5 of a union of 2.5
        self.assertAlmostEqual(checking.topic_overlap(["area-a/item-a"], ["area-a/item-b"]), 0.2)
        # a listed parent weighs 1 on its side: shared .5 of a union of 2
        self.assertAlmostEqual(checking.topic_overlap(["area-a"], ["area-a/item-a"]), 0.25)

    def test_read_draft_is_lenient_but_checks_topics(self):
        self.assertEqual(checking.read_draft({"title": " A  title ", "why": "ignored"}),
                         {"title": "A title", "problem": None, "decision": None, "topics": []})
        with self.assertRaisesRegex(ToolError, "check needs a title, problem or decision"):
            checking.read_draft({"why": "only a reason"})
        with self.assertRaisesRegex(ToolError, "c\\+\\+"):
            checking.read_draft({"title": "x", "topics": ["c++"]})
        with self.assertRaisesRegex(ToolError, "JSON object"):
            checking.read_draft([{"title": "x"}])


class CheckCommandTests(CliCase):
    def check(self, folder, draft, *argv):
        return self.json_of("check", "-", "--cwd", folder, *argv, stdin=json.dumps(draft))

    def test_same_problem_different_answer_comes_first(self):
        earlier = self.record(self.a)
        self.record(self.a, title="Retry outbound calls", problem="What happens when a call fails?",
                    decision="Retry three times.", topics=["area-b"])
        out = self.check(self.a, SAME_PROBLEM_OTHER_ANSWER)
        first = out["items"][0]
        self.assertEqual((out["kind"], first["id"]), ("check", earlier["id"]))
        self.assertTrue(first["match"]["same_problem"])
        self.assertEqual(first["match"]["shared_topics"], ["area-a", "area-a/item-a"])

    def test_the_same_problem_survives_a_budget_of_one(self):
        earlier = self.record(self.a, title="Use option A", problem="Which store holds the queue?",
                              decision="Option A.", topics=["area-c"])
        self.record(self.b, title="Queue store queue store choice", problem="Queue store for queue jobs?",
                    decision="Queue store queue option B queue.", topics=["area-a"])
        draft = {"title": "Queue store queue choice", "problem": "which store  holds the QUEUE?",
                 "decision": "Queue store queue option B.", "topics": ["area-a"]}
        (item,) = self.check(self.a, draft, "--budget", "1")["items"]
        self.assertEqual(item["id"], earlier["id"])
        self.assertTrue(item["match"]["same_problem"])

    def test_identical_draft_scores_one(self):
        self.record(self.a)
        draft = {k: v for k, v in sample_draft().items() if k in ("title", "problem", "decision", "topics")}
        self.assertEqual(self.check(self.a, draft)["items"][0]["match"]["score"], 1.0)

    def test_topic_only_candidate(self):
        self.record(self.a, title="Polling interval", problem="How often to poll?", decision="Every minute.")
        out = self.check(self.a, {"title": "Quiet hours", "topics": ["area-a/item-a"]})
        (item,) = out["items"]
        self.assertEqual(item["match"]["text"], 0)
        self.assertGreater(item["match"]["topics"], 0)

    def test_nothing_close(self):
        self.record(self.a)
        out = self.check(self.a, {"title": "Unrelated zebra", "topics": ["zoo"]})
        self.assertEqual(out["items"], [])

    def test_nothing_is_stored_and_retracted_is_left_out(self):
        gone = self.record(self.a)
        self.assertEqual(self.dmem("retract", gone["short"], "--cwd", self.a)[0], 0)
        out = self.check(self.a, SAME_PROBLEM_OTHER_ANSWER)
        self.assertEqual(out["items"], [])
        self.assertEqual(self.json_of("recall", "--cwd", self.a, "--status", "any")["items"][0]["id"], gone["id"])
        self.assertEqual(len(self.json_of("recall", "--cwd", self.a, "--status", "any")["items"]), 1)

    def test_shared_decision_of_another_project_is_labelled(self):
        refer(self.a, self.b)
        self.record(self.b)
        out = self.check(self.a, SAME_PROBLEM_OTHER_ANSWER)
        self.assertEqual(out["items"][0]["origin"], "other-project")
        self.assertIn("ensure", out)

    def test_private_decision_elsewhere_is_not_listed(self):
        self.record(self.b, scope="project")
        self.assertEqual(self.check(self.a, SAME_PROBLEM_OTHER_ANSWER)["items"], [])

    def test_current_project_wins_a_tie(self):
        refer(self.a, self.b)
        self.record(self.b)
        mine = self.record(self.a)
        out = self.check(self.a, SAME_PROBLEM_OTHER_ANSWER)
        self.assertEqual(out["items"][0]["id"], mine["id"])

    def test_budget_and_text_form(self):
        for n in range(4):
            self.record(self.a, title=f"Option {n} for sync")
        self.assertEqual(len(self.check(self.a, SAME_PROBLEM_OTHER_ANSWER, "--budget", "2")["items"]), 2)
        code, out, _ = self.dmem("check", "-", "--cwd", self.a, "--format", "text",
                                 stdin=json.dumps(SAME_PROBLEM_OTHER_ANSWER))
        self.assertEqual(code, 0)
        self.assertRegex(out.splitlines()[0], r" — score \d\.\d\d \(same problem; topics area-a, area-a/item-a\)$")

    def test_empty_draft_is_refused(self):
        code, _, err = self.dmem("check", "-", "--cwd", self.a, stdin='{"why": "x"}')
        self.assertEqual((code, err.strip()), (1, "check needs a title, problem or decision"))
