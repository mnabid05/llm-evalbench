import unittest

from evalbench.scoring import grade
from evalbench.suite import parse


def rubric(*rules):
    return parse(dict(id="order", prompt="extract", metric="rubric", expected=list(rules)))


class Checks(unittest.TestCase):
    amount = dict(name="amount", metric="numeric", expected=100, path=["items", 0, "amount"])
    valid = dict(name="flag", metric="json", expected=True, path=["ok"])

    def test_wrong_types_partial_credit_and_missing_fields(self):
        case = rubric(self.amount, self.valid)
        for text in ('{"items":[{"amount":"100"}],"ok":true}', '{"ok":true}'):
            value, checks = grade(case, text)
            self.assertEqual(value, 0.5)
            self.assertEqual(checks[0]["reason"], "missing field or wrong type")
        self.assertEqual(grade(case, '{"items":[{"amount":100}],"ok":true}')[0], 1)
        self.assertEqual(grade(case, 'bad')[1][0]["reason"], "invalid JSON")
        self.assertEqual(grade(case, '{"ok":1}')[0], 0)

    def test_text(self):
        case = rubric(dict(name="mention", metric="contains", expected="order id"),
                      dict(name="claim", metric="excludes", expected="tomorrow"),
                      dict(name="concise", metric="max_words", expected=3))
        self.assertEqual(grade(case, "Order\nID 123")[0], 1)
        self.assertEqual(grade(case, "Order ID arrives tomorrow")[0], 1/3)

    def test_invalid_specs(self):
        for rules in [[], [self.valid, self.valid], [dict(self.valid, path=[True])],
                      [dict(self.valid, metric="rubric")], [dict(self.valid, typo=42)]]:
            with self.assertRaises(ValueError):
                rubric(*rules)
