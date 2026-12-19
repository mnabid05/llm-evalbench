import unittest

from evalbench.artifacts import build
from evalbench.cases import Case
from evalbench.compare import compare, interval
from evalbench.providers import Reply
from evalbench.runner import evaluate


def fixture(answers):
    cases = [Case(k, "q", "yes") for k in answers]
    repeats = len(next(iter(answers.values())))
    rows = evaluate(cases, lambda k, p, t: Reply(answers[k][t-1]), repeats=repeats)
    return build(cases, rows, {"repeats": repeats})


class Comparison(unittest.TestCase):
    def test_paired_by_case_with_repeats(self):
        before = fixture({"a": ["yes", "yes"], "b": ["no", "no"]})
        after = fixture({"b": ["yes", "yes"], "a": ["yes", "no"]})
        diff = compare(before, after)
        self.assertEqual(diff["delta"], 0.25)
        self.assertEqual(diff["regressions"], ["a"])
        self.assertEqual(diff["bootstrap_95"], [-0.5, 1.0])

    def test_fixed_delta(self):
        self.assertEqual(interval({"a": 0.5, "b": 0.5}), [0.5, 0.5])

    def test_incompatible_reports(self):
        a = fixture({"a": ["yes"]})
        with self.assertRaises(ValueError):
            compare(a, fixture({"a": ["no", "no"]}))
        with self.assertRaises(ValueError):
            compare(a, fixture({"b": ["yes"]}))
        a["summary"]["overall"]["errors"] = 1
        with self.assertRaises(ValueError):
            compare(a, a)
