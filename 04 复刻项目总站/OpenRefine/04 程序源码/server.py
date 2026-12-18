"""User-facing entry: local HTTP UI + feature API for OpenRefine replica."""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from app import CATALOG, Workspace, run_all_checks

ROOT = Path(__file__).resolve().parent
INDEX = (ROOT / "index.html").read_bytes()


class App:
    def __init__(self, workspace: Path):
        self.ws = Workspace(workspace)
        self.cache = None

    def ensure(self):
        if self.cache is None:
            self.cache = run_all_checks(self.ws)
        return self.cache


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, code, body: bytes, ctype="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                self._send(200, INDEX, "text/html; charset=utf-8")
                return
            if path == "/api/catalog":
                self._send(200, json.dumps(CATALOG, ensure_ascii=False).encode("utf-8"))
                return
            self._send(404, b'{"error":"not found"}')

        def do_POST(self):
            path = urlparse(self.path).path
            if path.startswith("/api/run/"):
                fid = path.rsplit("/", 1)[-1]
                if fid not in CATALOG:
                    self._send(404, b'{"error":"unknown feature"}')
                    return
                row = app.ensure()[fid]
                trigger = CATALOG[fid]["触发"]
                payload = {
                    "功能": fid,
                    "触发": trigger,
                    "操作前": "未执行",
                    "操作后": row["正常"][trigger],
                    "重开": row["保存重开"],
                }
                self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                return
            self._send(404, b'{"error":"not found"}')

    return Handler


def main():
    parser = argparse.ArgumentParser(description="OpenRefine local replica")
    parser.add_argument("--workspace", default=".openrefine-workspace")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    app = App(Path(args.workspace))
    app.ws.install()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(app))
    host, port = server.server_address[:2]
    print(f"http://{host}:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
