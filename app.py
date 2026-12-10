
import argparse
import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from engine import Engine
from redis_engine import RedisEngine

MAX_BODY = 1024 * 1024
CLOUD_ENGINE = RedisEngine.from_env()
PUBLIC = Path(__file__).resolve().parent / "public"
DEMO_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/night-watch.css": ("night-watch.css", "text/css; charset=utf-8"),
    "/night-watch.js": ("night-watch.js", "text/javascript; charset=utf-8"),
}


def reject_constant(value):
    raise ValueError(f"Non-JSON number: {value}")


class NightWatchServer(ThreadingHTTPServer):
    request_queue_size = 128

    def __init__(self, address):
        self.engine = CLOUD_ENGINE
        if self.engine is None and os.getenv("VERCEL") != "1":
            self.engine = Engine()
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "NightWatch"
    sys_version = ""

    def setup(self):
        if hasattr(self.request, "settimeout"):
            self.request.settimeout(10)
        super().setup()

    def write_json(self, status, body):
        payload = json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            self.write_json(200, {"status": "ok"})
            return
        if path in DEMO_FILES:
            filename, content_type = DEMO_FILES[path]
            asset = PUBLIC / filename
            if asset.is_file():
                content = asset.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
        self.write_json(404, {"error": "NOT_FOUND"})


    def do_POST(self):
        if urlsplit(self.path).path != "/decide":
            self.write_json(404, {"error": "NOT_FOUND"})
            return
        engine = getattr(self.server, "engine", CLOUD_ENGINE)
        if engine is None:
            self.write_json(503, {"error": "STORAGE_NOT_CONFIGURED"})
            return
        self.handle_decision(engine)

    def handle_decision(self, engine):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise ValueError("Invalid body length")
            event = json.loads(self.rfile.read(size).decode("utf-8"), parse_constant=reject_constant)
        except (ValueError, OSError, RecursionError):
            self.write_json(400, {"error": "MALFORMED_JSON"})
            return
        try:
            status, body = engine.decide(event)
        except (OSError, RuntimeError, KeyError) as exc:
            logging.error("Decision unavailable: %s", type(exc).__name__)
            status, body = 503, {"error": "SERVICE_UNAVAILABLE"}
        self.write_json(status, body)

    def log_message(self, fmt, *args):
        logging.debug(fmt, *args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Night Watch API")
    parser.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=os.getenv("PORT", "8000"))
    args = parser.parse_args()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    with NightWatchServer((args.host, args.port)) as server:
        logging.info("Listening on %s:%s", *server.server_address)
        server.serve_forever()
