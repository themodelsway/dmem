import unittest

from dmem import model
from tests.support import fixed_time


def draft(**changes):
    raw = {"title": "Option A for sync", "problem": "How should records sync between nodes?",
           "decision": "Use option A: each node polls once a minute.",
           "why": "Option B needs a server nobody runs.", "context": "Nodes keep copies of the same records and drift apart when offline.",
           "decided_by": "agent", "approved_by": "user", "topics": ["area-a/item-a"]}
    raw.update(changes)
    return {k: v for k, v in raw.items() if v is not None}


class RequiredFieldTests(unittest.TestCase):
    def test_minimal_draft_gets_defaults(self):
        with fixed_time():
            clean, errors = model.validate(draft())
        self.assertEqual(errors, [])
        assert clean is not None
        self.assertEqual((clean["scope"], clean["source"], clean["when"]["precision"]), ("project", {"kind": "manual"}, "exact"))
        self.assertEqual(clean["when"]["shown"], "2026-11-27T10:00:00+00:00")

    def test_missing_why(self):
        self.assertEqual(model.validate(draft(why=None))[1], ["why is required"])

    def test_empty_text_counts_as_missing(self):
        self.assertIn("title is required", model.validate(draft(title="   "))[1])


class LimitTests(unittest.TestCase):
    def test_over_long_why_message(self):
        self.assertEqual(model.validate(draft(why="x" * 412))[1], ["why is 412 characters; keep it to 280 (2-3 lines)"])

    def test_each_limit(self):
        for field, limit in model.LIMITS.items():
            with self.subTest(field=field):
                self.assertEqual(model.validate(draft(**{field: "y" * limit}))[1], [])
                self.assertTrue(model.validate(draft(**{field: "y" * (limit + 1)}))[1][0].startswith(
                    f"{field} is {limit + 1} characters; keep it to {limit}"))

    def test_four_rejected_items(self):
        self.assertEqual(model.validate(draft(rejected=["a", "b", "c", "d"]))[1],
                         ["rejected allows at most 3 items, not 4"])

    def test_long_rejected_item(self):
        self.assertEqual(model.validate(draft(rejected=["ok", "z" * 81]))[1],
                         ["rejected item 2 is 81 characters; keep it to 80"])

    def test_whitespace_collapses_before_the_limit(self):
        clean, errors = model.validate(draft(why="line one\n\n   line two"))
        self.assertEqual(errors, [])
        assert clean is not None
        self.assertEqual(clean["why"], "line one line two")


class ValueTests(unittest.TestCase):
    def test_unknown_field(self):
        self.assertEqual(model.validate(draft(excerpt="raw text"))[1], ["excerpt is not a decision field"])

    def test_invalid_decider_lists_the_values(self):
        self.assertEqual(model.validate(draft(decided_by="team"))[1], [
            "decided_by must be one of user, agent, agent/<model>, where <model> is a short lowercase name such as "
            "claude-opus-5.5"])

    def test_agent_model_and_approval(self):
        clean, errors = model.validate(draft(decided_by="agent/model-a-1.2"))
        self.assertEqual(errors, [])
        assert clean is not None
        self.assertEqual((clean["decided_by"], clean["approved_by"]), ("agent/model-a-1.2", "user"))
        cases = [(draft(decided_by="agent/Model A"), "decided_by must be one of"),
                 (draft(decided_by="user"), "approved_by applies only when an agent decided"),
                 (draft(approved_by="agent"), "approved_by must be user")]
        for raw, message in cases:
            with self.subTest(message=message):
                self.assertIn(message, " ".join(model.validate(raw)[1]))

    def test_scope_default_and_invalid(self):
        self.assertEqual(model.validate(draft(scope="business"))[1], ["scope must be one of tech, project"])
        clean, _ = model.validate(draft(scope="tech"))
        assert clean is not None
        self.assertEqual(clean["scope"], "tech")

    def test_topics_normalized_and_counted(self):
        clean, _ = model.validate(draft(topics=["AREA-A/Item B", "area-a/item-b"]))
        assert clean is not None
        self.assertEqual(clean["topics"], ["area-a/item-b"])
        self.assertTrue(model.validate(draft(topics=[]))[1][0].startswith("topics needs 1 to 6"))
        self.assertTrue(model.validate(draft(topics=[f"t{i}" for i in range(7)]))[1][0].startswith("topics needs 1 to 6"))
        self.assertIn("c++", model.validate(draft(topics=["c++"]))[1][0])

    def test_links_and_source_shapes(self):
        self.assertEqual(model.validate(draft(links=[{"kind": "replaces", "to": "7F3K"}]))[1][0][:15], "each link needs")
        self.assertEqual(model.validate(draft(source={"kind": "manual", "text": "raw"}))[1][0][:12], "source needs")

    def test_not_an_object(self):
        self.assertEqual(model.validate(["x"])[1], ["a decision must be a JSON object"])


class WhenTests(unittest.TestCase):
    def test_month_day_and_exact(self):
        month = model.parse_when("2026-05")
        self.assertEqual((month["shown"], month["precision"], month["start"], month["end"]),
                         ("2026-05", "month", "2026-05-01T00:00:00+00:00", "2026-06-01T00:00:00+00:00"))
        self.assertEqual(model.parse_when("2026-12")["end"], "2027-01-01T00:00:00+00:00")
        self.assertEqual(model.parse_when("2026-05-03")["precision"], "day")
        exact = model.parse_when("2026-05-03T12:00:00+02:00")
        self.assertEqual((exact["precision"], exact["start"]), ("exact", "2026-05-03T10:00:00+00:00"))

    def test_coarser_precision_allowed_finer_refused(self):
        self.assertEqual(model.parse_when("2026-05-03", "month")["shown"], "2026-05")
        with self.assertRaisesRegex(ValueError, "only precise to the month"):
            model.parse_when("2026-05", "day")

    def test_time_without_zone_refused(self):
        with self.assertRaisesRegex(ValueError, "needs a time zone"):
            model.parse_when("2026-05-03T10:00:00")


class BatchTests(unittest.TestCase):
    def test_bad_item_two_rejects_the_batch(self):
        drafts, errors = model.validate_batch([draft(), draft(title="t" * 81), draft()])
        self.assertEqual(drafts, [])
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("[2] title is"))

    def test_good_batch_and_single_object(self):
        self.assertEqual(len(model.validate_batch([draft(), draft()])[0]), 2)
        self.assertEqual(len(model.validate_batch(draft())[0]), 1)


class EditValueTests(unittest.TestCase):
    def test_limits_apply_to_edits(self):
        with self.assertRaisesRegex(ValueError, "title is 81 characters"):
            model.edit_value("title", "t" * 81)

    def test_topics_and_rejected_forms(self):
        self.assertEqual(model.edit_value("topics", "AREA-A/ITEM-A, topic-b"), ["area-a/item-a", "topic-b"])
        self.assertEqual(model.edit_value("rejected", '["a", "b"]'), ["a", "b"])
        self.assertEqual(model.edit_value("rejected", "one option"), ["one option"])

    def test_not_editable(self):
        with self.assertRaisesRegex(ValueError, "cannot be edited"):
            model.edit_value("decided_by", "user")


if __name__ == "__main__":
    unittest.main()
