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
