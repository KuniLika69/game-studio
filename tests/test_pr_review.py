import io
import json
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from tools import pr_review


DIFF = """diff --git a/src/rules.rs b/src/rules.rs
--- a/src/rules.rs
+++ b/src/rules.rs
@@ -20,3 +20,4 @@
 fn exit_is_open(allowed: bool) -> bool {
-    allowed
+    let state = allowed;
+    !state
 }
"""


class DiffReviewTest(unittest.TestCase):
    def test_locations_exclude_context_and_deleted_lines(self):
        annotated, locations = pr_review.annotate_diff(DIFF)
        self.assertEqual(locations, {"src/rules.rs": {21, 22}})
        self.assertIn("OLD|    allowed", annotated)
        self.assertIn("NEW 21|    let state = allowed;", annotated)
        self.assertIn("NEW 22|    !state", annotated)
        quoted_path = DIFF.replace("+++ b/src/rules.rs", r'+++ "b/src/\320\267.rs"')
        self.assertEqual(pr_review.annotate_diff(quoted_path)[1], {"src/з.rs": {21, 22}})

    def test_discarded_findings_have_bad_or_duplicate_locations(self):
        known = {"file": "src/rules.rs", "line": 22, "message": "The condition is inverted."}
        fabricated = {**known, "line": 23}
        wrong_file = {**known, "file": "src/other.rs"}
        report = json.dumps({"findings": [known, fabricated, wrong_file, known]})
        self.assertEqual(pr_review.parse_findings(report, pr_review.annotate_diff(DIFF)[1]), ([known], 3))

    def test_invalid_schema_is_not_a_clean_review(self):
        for invalid in ("not a JSON review", '{"findings":[{"file":"x","line":true,"message":"x"}]}'):
            with self.subTest(invalid=invalid), self.assertRaises(pr_review.ReviewError):
                pr_review.parse_findings(invalid, pr_review.annotate_diff(DIFF)[1])
        self.assertEqual(pr_review.parse_findings('{"findings":[]}', pr_review.annotate_diff(DIFF)[1]), ([], 0))

    def test_remote_and_credentialed_endpoints_are_rejected(self):
        for endpoint in (
            "http://example.com/v1/chat/completions",
            "http://person:secret@127.0.0.1:8080/v1/chat/completions",
            "http://127.0.0.1:8080/v1/chat/completions?x=1",
            "http://127.0.0.1:8080/other",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(pr_review.ReviewError):
                pr_review.validate_endpoint(endpoint)

    def test_cli_uses_local_model_and_distinguishes_clean_from_failure(self):
        requests = []
        replies = iter(('{"findings":[]}', "invalid response"))

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                payload = {
                    "choices": [{"message": {"content": next(replies)}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100},
                }
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format, *args):
                pass

        with tempfile.TemporaryDirectory() as directory, HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                root = Path(directory)
                diff = root / "change.diff"
                diff.write_text(DIFF, encoding="utf-8")
                base = [
                    "pr_review.py", "--diff", str(diff), "--model", "fixture-model",
                    "--endpoint", f"http://127.0.0.1:{server.server_port}/v1/chat/completions", "--output",
                ]
                report = root / "clean.json"
                with patch("sys.argv", [*base, str(report)]), redirect_stdout(io.StringIO()):
                    code = pr_review.main()
                self.assertEqual(code, 0)
                clean = json.loads(report.read_text(encoding="utf-8"))
                self.assertEqual(clean["findings"], [])
                self.assertEqual(clean["usage"], {"prompt_tokens": 100})
                self.assertEqual(clean["reviewed_added_lines"], 2)
                self.assertEqual(requests[0]["model"], "fixture-model")
                self.assertIn(pr_review.annotate_diff(DIFF)[0], requests[0]["messages"][1]["content"])

                no_report = root / "failed.json"
                stderr = io.StringIO()
                with patch("sys.argv", [*base, str(no_report)]), redirect_stderr(stderr):
                    code = pr_review.main()
                self.assertEqual(code, 1)
                self.assertFalse(no_report.exists())
                self.assertIn("valid JSON", stderr.getvalue())
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
