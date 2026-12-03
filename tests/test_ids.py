import unittest

from dmem import ids
from dmem.base import ToolError
from tests.support import seeded_random


class UlidTests(unittest.TestCase):
    def test_shape_and_alphabet(self):
        value = ids.UlidSource(lambda: 1_790_000_000_000, seeded_random()).next()
        self.assertEqual(len(value), 26)
        self.assertTrue(set(value) <= set(ids.ALPHABET))

    def test_strictly_increasing_within_the_same_millisecond(self):
        source = ids.UlidSource(lambda: 1_790_000_000_000, seeded_random())
        values = [source.next() for _ in range(500)]
        self.assertEqual(values, sorted(values))
        self.assertEqual(len(set(values)), 500)

    def test_clock_going_back_does_not_break_order(self):
        times = iter([2_000, 1_000, 3_000])
        source = ids.UlidSource(lambda: next(times), seeded_random())
        values = [source.next() for _ in range(3)]
        self.assertEqual(values, sorted(values))

    def test_seeded_source_repeats(self):
        make = lambda: ids.UlidSource(lambda: 5, seeded_random(3)).next()  # noqa: E731
        self.assertEqual(make(), make())

    def test_new_id_has_prefix(self):
        previous = ids.use_source(ids.UlidSource(lambda: 5, seeded_random()))
        try:
            self.assertTrue(ids.new_id("D").startswith("D-"))
        finally:
            ids.use_source(previous)


SET = ["D-01AAAAAAAAAAAAAAAAAAAA7F3K", "D-01AAAAAAAAAAAAAAAAAAAB7F3K", "D-01AAAAAAAAAAAAAAAAAAAAQ9XZ"]


class ShortFormTests(unittest.TestCase):
    def test_unique_ids_get_four_characters(self):
        self.assertEqual(ids.short_forms(SET)["D-01AAAAAAAAAAAAAAAAAAAAQ9XZ"], "D-Q9XZ")

    def test_shared_suffixes_grow_until_unique(self):
        forms = ids.short_forms(SET)
        self.assertEqual(forms["D-01AAAAAAAAAAAAAAAAAAAA7F3K"], "D-A7F3K")
        self.assertEqual(forms["D-01AAAAAAAAAAAAAAAAAAAB7F3K"], "D-B7F3K")

    def test_resolve_by_suffix_any_case_with_or_without_prefix(self):
        self.assertEqual(ids.resolve("q9xz", SET), SET[2])
        self.assertEqual(ids.resolve("D-Q9XZ", SET), SET[2])
        self.assertEqual(ids.resolve(SET[0], SET), SET[0])

    def test_ambiguous_suffix_lists_both_longer(self):
        with self.assertRaises(ToolError) as caught:
            ids.resolve("7F3K", SET)
        self.assertIn("D-A7F3K", str(caught.exception))
        self.assertIn("D-B7F3K", str(caught.exception))

    def test_unknown_and_too_short(self):
        with self.assertRaisesRegex(ToolError, "No decision with id ZZZZ"):
            ids.resolve("ZZZZ", SET)
        with self.assertRaisesRegex(ToolError, "too short"):
            ids.resolve("7F3", SET)


if __name__ == "__main__":
    unittest.main()
