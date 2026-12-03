"""Minimal read-only health endpoint for the Vercel preview deployment."""

import json
from http.server import BaseHTTPRequestHandler


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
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
