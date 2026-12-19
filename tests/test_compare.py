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


class Policy(unittest.TestCase):
    def test_critical_decline_overrides_net_gain(self):
        from evalbench.policy import assess

        cases = [Case(k, "q", "yes", tags=("critical",) if k == "a" else ()) for k in "abc"]

        def run(answers):
            rows = evaluate(cases, lambda k, p, t: Reply("yes" if k in answers else "no"))
            return build(cases, rows, {"repeats": 1})

        result = assess(run("a"), run("bc"), {"min_delta": 0}, {"critical": {"max_regressions": 0}})
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["comparison"]["tags"]["critical"]["delta"], -1)
        self.assertEqual([r["passed"] for r in result["rules"]], [True, False])

    def test_stable_pass_does_not_hide_score_drift(self):
        case = Case("a", "q", "one two", "token_f1", threshold=0.5)

        def run(text):
            return build([case], evaluate([case], lambda *a: Reply(text)), {"repeats": 1})

        diff = compare(run("one two"), run("one"))
        self.assertLess(diff["score_delta"], 0)
        self.assertEqual(diff["regressions"], [])

    def test_mistyped_rules_fail_closed(self):
        from evalbench.policy import validate

        for gates in ({"min_pas": 1}, {"min_pass": True}, {"max_regressions": 0.1}):
            with self.assertRaises(ValueError):
                validate(gates, {}, set())
        with self.assertRaises(ValueError):
            validate({}, {"critica1": {}}, {"critical"})
