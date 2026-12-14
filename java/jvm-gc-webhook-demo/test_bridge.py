import http.client
import io
import json
import threading
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import bridge


@contextmanager
def running(handler):
    with HTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.status = 200
        self.result = {"ok": True, "type": "gc", "stats": {
            "events_total": 1, "total_pause_ms": 8.5, "jvm_args": ["PRIVATE-ARG"]
        }}
        test = self

        class Analyzer(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                test.calls.append((self.path, dict(self.headers), json.loads(body)))
                self.send_response(test.status)
                self.end_headers()
                self.wfile.write(json.dumps(test.result).encode())

            def log_message(self, *args):
                pass

        self.log = io.StringIO()
        self.enterContext(redirect_stdout(self.log))
        self.enterContext(redirect_stderr(self.log))
        port = self.enterContext(running(Analyzer))
        self.enterContext(patch.object(bridge, "ANALYZER_PORT", port))
        self.port = self.enterContext(running(bridge.Webhook))
        self.payload = json.loads(Path(__file__).with_name("alert.json").read_text())

    def post(self, payload):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request("POST", "/webhook", json.dumps(payload), {
                "Content-Type": "application/json", "Authorization": "Bearer PRIVATE-TOKEN"
            })
            response = conn.getresponse()
            return response.status, response.read().decode()
        finally:
            conn.close()

    def test_grouped_alerts_send_only_the_sample_and_report_only_numbers(self):
        firing = self.payload["alerts"][0]
        firing["annotations"] = {"summary": "PRIVATE-ALERT"}
        self.payload["alerts"] = [dict(firing, status="resolved"), firing, firing]
        status, body = self.post(self.payload)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"events_total": 1, "total_pause_ms": 8.5})
        self.assertEqual(len(self.calls), 1)
        path, headers, request = self.calls[0]
        self.assertEqual(path, "/api/integrations/analyze")
        self.assertNotIn("Authorization", headers)
        sample = Path(__file__).with_name("sample-gc.txt").read_text()
        self.assertEqual(request, {"type": "gc", "content": sample})
        self.assertNotIn("PRIVATE", repr(self.calls) + body + self.log.getvalue())
        self.assertIn("total_pause_ms", self.log.getvalue())

    def test_resolved_or_unrelated_alerts_are_skipped(self):
        firing = self.payload["alerts"][0]
        self.payload["alerts"] = [dict(firing, status="resolved"), dict(firing, labels={})]
        self.assertEqual(self.post(self.payload), (204, ""))
        self.assertEqual(self.calls, [])

    def test_malformed_payload(self):
        self.assertEqual(self.post({"alerts": "invalid"})[0], 400)
        self.assertEqual(self.calls, [])

    def test_analyzer_error_does_not_disclose_error_body(self):
        self.status, self.result = 503, {"detail": "PRIVATE-ERROR"}
        status, body = self.post(self.payload)
        self.assertEqual(status, 502)
        self.assertNotIn("PRIVATE", body + self.log.getvalue())


if __name__ == "__main__":
    unittest.main()
