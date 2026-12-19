import unittest

from evalbench.cases import Case
from evalbench.providers import ProviderError, Reply
from evalbench.runner import evaluate


class Runner(unittest.TestCase):
    def test_order_and_capture(self):
        cases = [Case(key, "x", key) for key in ("b", "a")]
        rows = evaluate(cases, lambda k, p, t: Reply(k), repeats=2, workers=3)
        self.assertEqual([(r["id"], r["trial"]) for r in rows],
                         [("b", 1), ("b", 2), ("a", 1), ("a", 2)])
        self.assertTrue(all(row["passed"] and "output" not in row for row in rows))

    def test_failure_cannot_match_empty_reference(self):
        def flaky(key, prompt, trial):
            if trial == 1:
                raise ProviderError("HTTP 503")
            return Reply("")

        a, b = evaluate([Case("x", "q", "")], flaky, repeats=2, capture=True)
        self.assertFalse(a["passed"])
        self.assertIsNone(a["output"])
        self.assertTrue(b["passed"])

    def test_partial_usage_and_mixed_outcomes(self):
        from evalbench.summary import summarize

        case = Case("x", "q", "yes", tags=("a", "b"))
        rows = evaluate([case], lambda k, p, t: Reply("yes", 10, 2) if t == 1
                        else Reply("no"), repeats=2)
        stats = summarize(rows)
        self.assertEqual(stats["tags"]["a"], stats["overall"])
        self.assertEqual(stats["overall"]["unstable_cases"], 1)
        self.assertEqual(stats["overall"]["usage_trials"], 1)
        self.assertEqual(stats["overall"]["pass_rate"], 0.5)
