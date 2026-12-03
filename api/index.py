"""Read-only Vercel preview routes for the report viewer and health status."""

import json
from pathlib import Path
from http.server import BaseHTTPRequestHandler


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in {"/", "/index.html"}:
            page = Path(__file__).resolve().parents[1] / "index.html"
            try:
                body = page.read_bytes()
            except OSError:
                self.send_error(404, "Report viewer page was not found.")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        payload = {
            "status": "ok",
            "platform": "AI Multi-Agent Financial Research Platform",
            "mode": "research-only",
            "agents": 9,
            "web_research_enabled": False,
            "real_money_execution": False,
        }
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.send_error(405, "This preview exposes read-only status only.")
