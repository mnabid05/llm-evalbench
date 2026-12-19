import unittest

from evalbench.cases import Case
from evalbench.scoring import score


class Grading(unittest.TestCase):
    def test_exact_preserves_whitespace(self):
        self.assertEqual(score(Case("a", "copy", "Hi"), "Hi\n"), 0)

    def test_normalized_handles_unicode(self):
        case = Case("a", "copy", "Straße eins", "normalized")
        self.assertEqual(score(case, "  STRASSE\nEins"), 1)
        self.assertEqual(score(case, "strasse zwei"), 0)

    def test_numeric_inclusive_boundary(self):
        case = Case("a", "round", 0.3, "numeric", tolerance=0.1)
        self.assertEqual(score(case, "4e-1"), 1)
        for answer in ("0.401", "NaN", "0.3kg", "Infinity", "0.3_0"):
            self.assertEqual(score(case, answer), 0)

    def test_json_rejects_duplicate_keys_and_bool_as_int(self):
        case = Case("a", "extract", {"a": 1, "b": False}, "json")
        self.assertEqual(score(case, '{"b":false, "a":1}'), 1)
        for answer in ('{"a":1,"b":0}', '{"a":0,"a":1,"b":false}', "bad", "NaN"):
            self.assertEqual(score(case, answer), 0)

    def test_f1_counts_repeated_tokens(self):
        case = Case("a", "name", "red blue", "token_f1")
        self.assertAlmostEqual(score(case, "Red red blue"), 0.8)
        self.assertEqual(score(case, ""), 0)
        self.assertEqual(score(Case("b", "empty", "", "token_f1"), ""), 1)

    def test_long_answer_just_beyond_tolerance(self):
        case = Case("x", "round", 0.3, "numeric", tolerance=0.1)
        self.assertEqual(score(case, "0.4000000000000000000000000000001"), 0)
