"""Analyze the bundled GC log when a matching SigNoz webhook arrives."""

import http.client
import json
import math
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ANALYZER_PORT = 8000
SAMPLE = Path(__file__).with_name("sample-gc.txt")
MAX_BYTES = 64 * 1024


def analyze_sample():
    body = json.dumps({"type": "gc", "content": SAMPLE.read_text(encoding="utf-8")})
    conn = http.client.HTTPConnection("127.0.0.1", ANALYZER_PORT, timeout=5)
    try:
        conn.request("POST", "/api/integrations/analyze", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("analysis failed")
        data = response.read(MAX_BYTES + 1)
    finally:
        conn.close()
    if len(data) > MAX_BYTES:
        raise ValueError("report too large")
    report = json.loads(data)
    if not isinstance(report, dict) or report.get("ok") is not True or report.get("type") != "gc":
        raise ValueError("unexpected report")
    stats = report.get("stats")
    if not isinstance(stats, dict):
        raise ValueError("missing statistics")
    events, pause = stats.get("events_total"), stats.get("total_pause_ms")
    if type(events) is not int or events < 1:
        raise ValueError("invalid event count")
    if type(pause) not in (int, float) or pause < 0 or not math.isfinite(pause):
        raise ValueError("invalid pause time")
    return {"events_total": events, "total_pause_ms": pause}


class Webhook(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        # Request paths and error messages can contain alert metadata.
        pass

    def reply(self, status, body=None):
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        if data:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/webhook":
            return self.reply(404)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_BYTES:
                return self.reply(413)
            if length < 1:
                return self.reply(400)
            payload = json.loads(self.rfile.read(length))
        except (ValueError, RecursionError):
            return self.reply(400)
        if not isinstance(payload, dict) or not isinstance(payload.get("alerts"), list):
            return self.reply(400)
        for alert in payload["alerts"]:
            if not isinstance(alert, dict) or alert.get("status") != "firing":
                continue
            labels = alert.get("labels")
            if isinstance(labels, dict) and labels.get("service") == "gc-demo":
                break
        else:
            return self.reply(204)

        try:
            summary = analyze_sample()
        except (OSError, ValueError, OverflowError, RecursionError, http.client.HTTPException):
            return self.reply(502, {"error": "Local GC analysis failed"})
        print(json.dumps(summary), flush=True)
        self.reply(200, summary)


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 8099), Webhook) as server:
        print("Listening on http://127.0.0.1:8099/webhook", flush=True)
        server.serve_forever()
