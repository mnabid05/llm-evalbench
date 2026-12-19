import tempfile
import unittest
from pathlib import Path

from evalbench.suite import fingerprint, load, parse


class Suite(unittest.TestCase):
    row = dict(id="x", prompt="answer", expected="a")

    def test_invalid_options(self):
        for updates in (dict(metric="other"), dict(tags="a"), dict(threshold=True),
                        dict(expected=9), dict(typo=1), dict(tolerance=0),
                        dict(threshold=0), dict(metric="numeric", expected=True)):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                parse({**self.row, **updates})

    def test_line_number_even_if_filtered(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cases"
            path.write_text('{"id":"x","prompt":"x","expected":"a"}\n' * 2)
            with self.assertRaisesRegex(ValueError, ":2: duplicate"):
                load(path, "other")

    def test_fingerprint_tracks_prompt_but_ignores_order(self):
        a, b = parse(self.row), parse(dict(self.row, id="y"))
        self.assertEqual(fingerprint([a, b]), fingerprint([b, a]))
        self.assertNotEqual(fingerprint([a]), fingerprint([parse(dict(self.row, prompt="b"))]))
