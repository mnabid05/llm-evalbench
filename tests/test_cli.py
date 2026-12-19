import io
import json
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from evalbench.artifacts import read
from evalbench.cli import main


class CLI(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.suite = self.root / "cases.jsonl"
        self.suite.write_text('{"id":"q","prompt":"private prompt","expected":"private answer"}')
        self.out = self.root / "run.json"
        self.answers = self.root / "answers.json"
        self.answers.write_text('{"q":"<script>bad()</script>"}')

    def call(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main([str(arg) for arg in args])

    def run_cli(self, *args):
        return self.call("run", self.suite, "--out", self.out, *args)

    def test_failures_and_escaped_html(self):
        self.assertEqual(self.run_cli("--replay", self.answers, "--min-pass", 1, "--capture"), 1)
        html = self.root / "index.html"
        self.assertEqual(self.call("report", self.out, "--out", html), 0)
        self.assertIn("&lt;script&gt;", html.read_text())
        self.assertNotIn("<script>", html.read_text())
        self.assertEqual(self.call("report", self.out, "--out", self.out), 2)

    def test_missing_trial_or_input_collision(self):
        self.assertEqual(self.run_cli("--replay", self.answers, "--repeats", 2), 2)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.run_cli("--replay", self.answers, "--out", self.suite), 2)

    def test_tampered_report(self):
        self.assertEqual(self.run_cli("--replay", self.answers), 0)
        doc = read(self.out)
        doc["results"][0]["passed"] = True
        self.out.write_text(json.dumps(doc))
        self.assertEqual(self.call("compare", self.out, self.out), 2)

    def test_demo_regression(self):
        suite = Path(__file__).resolve().parents[1] / "examples" / "support.jsonl"
        for variant, passed in [("baseline", 9), ("candidate", 11)]:
            result = self.root / variant
            self.assertEqual(self.call("run", suite, "--replay", suite.with_name(variant + ".json"),
                                       "--out", result, "--workers", 3), 0)
            self.assertEqual(read(result)["summary"]["overall"]["passed"], passed)
        self.assertEqual(self.call("compare", self.root / "baseline", self.root / "candidate",
                                   "--max-regressions", 0), 1)

    @patch.dict("os.environ", {"TEST_KEY": "fixture-only-token"})
    def test_http_contract(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.headers["Authorization"], body))
                self.send_response(200 if self.path == "/ok" else 401)
                self.end_headers()
                self.wfile.write(json.dumps({
                    "choices": [{"message": {"content": "private answer"}}],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 2}
                }).encode())

        try:
            server = HTTPServer(("127.0.0.1", 0), Handler)
        except PermissionError:
            self.skipTest("loopback sockets unavailable")
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        for route, status in [("ok", 0), ("bad", 2)]:
            url = f"http://127.0.0.1:{server.server_port}/{route}"
            self.assertEqual(self.run_cli("--endpoint", url, "--model", "test",
                                          "--key-env", "TEST_KEY"), status)
            self.assertEqual(seen[-1], ("Bearer fixture-only-token", {
                "model": "test", "messages": [{"role": "user", "content": "private prompt"}]}))
            for secret in ("private prompt", "private answer", "fixture-only-token"):
                self.assertNotIn(secret, self.out.read_text())
            stats = read(self.out)["summary"]["overall"]
            if status == 0:
                self.assertEqual(stats["output_tokens"], 2)
                self.assertEqual(stats["passed"], 1)
            else:
                self.assertEqual(stats["errors"], 1)

    @patch.dict("os.environ", {"TEST_KEY": "fixture-only-token"})
    @patch("evalbench.chat.build_opener")
    def test_transport_boundary(self, opener):
        response = opener.return_value.open.return_value.__enter__.return_value
        response.read.return_value = b'{"choices":[{"message":{"content":"private answer"}}]}'
        self.assertEqual(self.run_cli("--endpoint", "https://example.org/chat", "--model", "test",
                                      "--key-env", "TEST_KEY"), 0)
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer fixture-only-token")
        self.assertEqual(json.loads(request.data)["messages"],
                         [{"role": "user", "content": "private prompt"}])
        self.assertEqual(read(self.out)["summary"]["overall"]["passed"], 1)
        for secret in ("private prompt", "private answer", "fixture-only-token"):
            self.assertNotIn(secret, self.out.read_text())

    def test_missing_report_metadata(self):
        self.assertEqual(self.run_cli("--replay", self.answers), 0)
        doc = read(self.out)
        del doc["results"][0]["metric"]
        self.out.write_text(json.dumps(doc))
        self.assertEqual(self.call("report", self.out, "--out", self.root / "report.html"), 2)

    @patch("evalbench.chat.build_opener")
    def test_rescore_without_network(self, opener):
        self.answers.write_text('{"q":"PRIVATE ANSWER"}')
        self.assertEqual(self.run_cli("--replay", self.answers, "--capture"), 0)
        suite = json.loads(self.suite.read_text())
        self.suite.write_text(json.dumps(dict(suite, metric="normalized")))
        dest = self.root / "rescored.json"
        self.assertEqual(self.call("rescore", self.out, self.suite, "--out", dest), 0)
        self.assertEqual(read(dest)["summary"]["overall"]["passed"], 1)
        self.assertEqual(read(self.out)["summary"]["overall"]["passed"], 0)
        self.assertNotIn("PRIVATE ANSWER", dest.read_text())
        self.assertEqual(read(dest)["config"]["rescored_from"]["suite"], read(self.out)["suite"])
        self.assertEqual(self.call("rescore", dest, self.suite, "--out", self.out), 2)
        self.suite.write_text(json.dumps(dict(suite, prompt="changed")))
        self.assertEqual(self.call("rescore", self.out, self.suite, "--out", dest), 2)
        opener.assert_not_called()

    def test_reject_malformed_evidence_and_labels(self):
        self.assertEqual(self.run_cli("--replay", self.answers, "--capture"), 0)
        source = read(self.out)
        path = self.root / "bad.json"
        for update in ({"checks": "invalid"}, {"tags": ["x", "x"]}, {"output": None},
                       {"threshold": 0.7}, {"tags": ["injected"]}):
            trial = dict(source["results"][0], **update)
            path.write_text(json.dumps(dict(source, results=[trial])))
            with self.subTest(change=update):
                self.assertEqual(self.call("compare", self.out, path, "--out", self.root / "new"), 2)
                self.assertFalse((self.root / "new").exists())

    def test_reject_hidden_capture(self):
        self.assertEqual(self.run_cli("--replay", self.answers, "--capture"), 0)
        doc = read(self.out)
        doc["config"]["capture"] = False
        self.out.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "capture"):
            read(self.out)

    def test_focus_exports_only_regressions_and_can_run_again(self):
        from evalbench.suite import load

        examples = Path(__file__).resolve().parents[1] / "examples"
        suite = examples / "support.jsonl"
        exp = self.root / "demo"
        self.assertEqual(self.call("experiment", examples / "release.toml", "--out", exp), 1)
        target = self.root / "focus.jsonl"
        args = ["focus", suite, exp / "run-fast.json", "--baseline", exp / "run-current.json",
                "--out", target]
        self.assertEqual(self.call(*args), 0)
        self.assertEqual([case.id for case in load(target)], ["abstain"])
        self.assertEqual(self.call(*args), 2)
        self.assertEqual(self.call("run", target, "--replay", examples / "guarded.json",
                                   "--min-pass", 1, "--out", self.out), 0)
        self.assertEqual(self.call("focus", self.suite, self.out, "--out", self.root / "x"), 2)
        self.assertEqual(self.call("focus", target, self.out, "--out", self.root / "x"), 2)
        self.assertFalse((self.root / "x").exists())

    def test_no_implicit_release_approval(self):
        self.assertEqual(self.run_cli("--replay", self.answers), 0)
        folder = self.root / "comparison"
        self.assertEqual(self.call("compare", self.out, self.out, "--out", folder), 0)
        doc = json.loads((folder / "decision.json").read_text())
        self.assertEqual(doc["decisions"]["candidate"]["status"], "review")
        self.assertIn("no release rules", (folder / "index.html").read_text())
        self.assertIn("<skipped", (folder / "junit.xml").read_text())
