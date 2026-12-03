import unittest

from dmem import topics


class NormalizeTests(unittest.TestCase):
    def test_valid_keys(self):
        cases = {"AREA-A/Item B": "area-a/item-b", "postgresql": "postgresql", " run  sync ": "run-sync",
                 "area-a/item-a": "area-a/item-a", "a/b-c/d1": "a/b-c/d1"}
        for given, expected in cases.items():
            with self.subTest(given=given):
                self.assertEqual(topics.normalize(given), expected)

    def test_invalid_keys_name_the_topic(self):
        for given in ("area-a//item-a", "/area-a", "area-a/", "c++", "bad_key", "", "a--b"):
            with self.subTest(given=given), self.assertRaisesRegex(ValueError, "letters, digits and dashes"):
                topics.normalize(given)

    def test_hint_for_well_known_names(self):
        with self.assertRaisesRegex(ValueError, "`cpp`"):
            topics.normalize("C++")


class ParentTests(unittest.TestCase):
    def test_parents_nearest_last(self):
        self.assertEqual(topics.parents("a/b/c"), ["a", "a/b"])
        self.assertEqual(topics.parents("area-a"), [])

    def test_with_ancestors_once_each(self):
        self.assertEqual(topics.with_ancestors(["area-a/item-a", "area-a/item-b", "topic-b"]),
                         ["area-a", "area-a/item-a", "area-a/item-b", "topic-b"])


if __name__ == "__main__":
    unittest.main()
