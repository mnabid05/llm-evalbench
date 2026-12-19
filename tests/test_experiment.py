import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evalbench import experiment
from evalbench.artifacts import read
from evalbench.providers import ProviderError, Reply

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class Experiment(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "results"

    def test_same_headline_different_decisions(self):
        plan = experiment.prepare(EXAMPLES / "release.toml")
        summary, runs = experiment.execute(plan, self.out, max_requests=0)
        self.assertEqual(summary["exit_code"], 1)
        for name, expected in [("fast", "blocked"), ("guarded", "pass")]:
            self.assertEqual(summary["runs"][name]["overall"]["passed"], 11)
            self.assertEqual(summary["decisions"][name]["status"], expected)
            self.assertNotIn("output", runs[name]["results"][0])
        self.assertEqual(json.loads((self.out / "decision.json").read_text()), summary)
        self.assertEqual(read(self.out / "run-fast.json"), runs["fast"])
        with self.assertRaisesRegex(ValueError, "empty output"):
            experiment.execute(plan, self.out)

    @patch("evalbench.chat.build_opener")
    def test_plan_never_calls_live_endpoint(self, opener):
        path = EXAMPLES / "live.toml"
        plan = experiment.prepare(path)
        self.assertEqual(plan.describe()["max_requests"], 144)
        with self.assertRaisesRegex(ValueError, "endpoint"):
            experiment.execute(plan, self.out)
        plan = experiment.prepare(path, endpoint="https://example.org/chat")
        with self.assertRaisesRegex(ValueError, "cap"):
            experiment.execute(plan, self.out, 143)
        opener.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_provider_errors_invalidate_decision(self):
        plan = experiment.prepare(EXAMPLES / "live.toml")

        def fail(*args):
            raise ProviderError("transport error")

        plan.variants[0].provider = fail
        plan.variants[1].provider = lambda *args: Reply("yes")
        summary, _ = experiment.execute(plan, self.out)
        self.assertEqual(summary["exit_code"], 2)
        self.assertIsNone(summary["decisions"]["revised"]["comparison"])
        self.assertEqual(summary["decisions"]["revised"]["errors"]["baseline"], 36)

    def test_config_rejects_unknown_keys_and_unsafe_names(self):
        for extra in ('url="https://example.org"', 'workers=true', 'baseline="other"'):
            config = self.root / "bad.toml"
            config.write_text(extra + '\nsuite="suite.jsonl"')
            (self.root / "suite.jsonl").write_bytes((EXAMPLES / "support.jsonl").read_bytes())
            with self.assertRaises(ValueError):
                experiment.prepare(config)
        config.write_text('suite="suite.jsonl"\nbaseline="a"\n[variants.a]\nmodel="q"\n'
                          '[variants."../escape"]\nmodel="r"')
        with self.assertRaisesRegex(ValueError, "variant names"):
            experiment.prepare(config)

    def test_ci_exports_exclude_captured_text(self):
        from xml.etree import ElementTree as ET

        plan = experiment.prepare(EXAMPLES / "release.toml", capture=True)
        experiment.execute(plan, self.out)
        xml = ET.parse(self.out / "junit.xml").getroot()
        self.assertEqual(xml.attrib["tests"], "2")
        self.assertEqual(xml.attrib["failures"], "1")
        self.assertIn("critical", xml.find("testcase/failure").text)
        md = (self.out / "summary.md").read_text()
        self.assertIn("BLOCKED", md)
        for artifact in ("summary.md", "junit.xml", "decision.json"):
            self.assertNotIn("Friday", (self.out / artifact).read_text())

    def test_standalone_review_escapes_answers_and_pins_script(self):
        import base64
        import hashlib
        import re

        plan = experiment.prepare(EXAMPLES / "release.toml", capture=True)
        answer = '</pre><script>alert(123)</script><img src="network">'
        plan.variants[1].provider = lambda *args: Reply(answer)
        experiment.execute(plan, self.out)
        html = (self.out / "index.html").read_text()
        self.assertNotIn(answer, html)
        self.assertIn("&lt;script&gt;alert(123)&lt;/script&gt;", html)
        scripts = re.findall(r"<script>(.*?)</script>", html, re.DOTALL)
        self.assertEqual(len(scripts), 1)
        digest = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", html)
        self.assertEqual(html.count('class="case"'), 12)
        self.assertIn("Regressions", html)
        self.assertNotIn("<script src", html)

    def test_review_honors_capture_flag(self):
        plan = experiment.prepare(EXAMPLES / "release.toml")
        experiment.execute(plan, self.out)
        html = (self.out / "index.html").read_text()
        self.assertNotIn("Friday", html)
        self.assertIn("Answer omitted", html)

    def test_resume_retries_only_transport_errors(self):
        from unittest.mock import Mock

        path = EXAMPLES / "live.toml"
        endpoint = "https://example.org/chat"
        plan = experiment.prepare(path, endpoint=endpoint)

        def intermittent(key, prompt, trial):
            if key == "abstain" and trial == 2:
                raise ProviderError("HTTP 503")
            return Reply("wrong but completed")

        plan.variants[0].provider = intermittent
        plan.variants[1].provider = lambda *args: Reply("wrong but completed")
        experiment.execute(plan, self.out)
        resumed = experiment.prepare(path, endpoint=endpoint, resume_from=self.out)
        self.assertEqual(resumed.describe()["max_requests"], 2)
        first = Mock(return_value=Reply("UNKNOWN"))
        second = Mock(side_effect=AssertionError)
        resumed.variants[0].provider = first
        resumed.variants[1].provider = second
        summary, runs = experiment.execute(resumed, self.root / "retry", max_requests=2)
        self.assertEqual(first.call_count, 1)
        self.assertEqual(first.call_args.args[0::2], ("abstain", 2))
        second.assert_not_called()
        self.assertEqual(summary["plan"]["variants"]["original"]["reused"], 35)
        self.assertEqual(runs["original"]["summary"]["overall"]["errors"], 0)
        self.assertEqual(read(self.out / "run-original.json")["summary"]["overall"]["errors"], 1)
        for changed in [dict(endpoint="https://other.org"), dict(endpoint=endpoint, capture=True)]:
            with self.assertRaisesRegex(ValueError, "incompatible"):
                experiment.prepare(path, resume_from=self.out, **changed)

    def test_published_demo_matches_current_renderer(self):
        plan = experiment.prepare(EXAMPLES / "release.toml", capture=True)
        experiment.execute(plan, self.out)
        expected = EXAMPLES.parent / "docs" / "release-review.html"
        self.assertEqual((self.out / "index.html").read_text(encoding="utf-8"),
                         expected.read_text(encoding="utf-8"),
                         "Regenerate docs/release-review.html after changing the demo.")
