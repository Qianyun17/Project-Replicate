#!/usr/bin/env python3
from __future__ import annotations
"""Stage 7 clean-copy server-restart + browser-reopen smoke driver for Tally-AI-Collector."""

import base64
import json
import os
import pathlib
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SRC_DIR = pathlib.Path("04 程序源码")
SERVER_PY = SRC_DIR / "server.py"
ENTRY_HTML = SRC_DIR / "index.html"


class SimpleCDP:
    def __init__(self, ws_url: str):
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake failed")
            buf += chunk
        self._buf = buf.split(b"\r\n\r\n", 1)[1]
        self._id = 0

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("WebSocket closed")
            self._buf += chunk
        res = self._buf[:n]
        self._buf = self._buf[n:]
        return res

    def _send_text(self, text: str):
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _recv_msg(self) -> dict:
        while True:
            b1, b2 = self._read_exact(2)
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            data = self._read_exact(length)
            if opcode == 0x8:
                raise RuntimeError("WebSocket close frame")
            if opcode == 0x9:
                continue
            if opcode == 0x1:
                return json.loads(data.decode("utf-8"))

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        cid = self._id
        self._send_text(json.dumps({"id": cid, "method": method, "params": params or {}}))
        while True:
            msg = self._recv_msg()
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error {method}: {msg['error']}")
                return msg.get("result", {})

    def eval_js(self, expr: str):
        res = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def wait_js(self, cond_expr: str, timeout: float = 10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.eval_js(cond_expr):
                return
            time.sleep(0.06)
        raise RuntimeError(f"Timeout waiting for: {cond_expr}")

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_json(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def start_server(port: int, data_dir: str) -> subprocess.Popen:
    srv = subprocess.Popen(
        [sys.executable, "-B", str(SERVER_PY), "--host", "127.0.0.1", "--port", str(port), "--data-dir", data_dir],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(50):
        try:
            st, _ = http_json(f"http://127.0.0.1:{port}/api/health")
            if st == 200:
                return srv
        except Exception:
            time.sleep(0.1)
    srv.terminate()
    raise RuntimeError("server.py did not start")


def main():
    if not SERVER_PY.is_file() or not ENTRY_HTML.is_file():
        print("Missing 04 程序源码/server.py or 04 程序源码/index.html", file=sys.stderr)
        sys.exit(1)

    port = find_free_port()
    data_dir = tempfile.mkdtemp(prefix="collector_smoke_data_")
    base_url = f"http://127.0.0.1:{port}"
    srv = start_server(port, data_dir)

    # Create case, issue token, submit quote + file
    st1, _ = http_json(f"{base_url}/api/cases", "POST", {"id": "PO-SMK-01", "counterpart": "明光部件", "template_id": "tpl_procurement"})
    assert st1 == 201
    _, tdata = http_json(f"{base_url}/api/cases/PO-SMK-01/token", "POST", {"ttl_seconds": 3600})
    b64 = base64.b64encode("smoke-quote-content".encode("utf-8")).decode("ascii")
    st2, _ = http_json(f"{base_url}/api/portal/submit", "POST", {
        "token": tdata["token"],
        "submission_key": "smk-01",
        "fields": {"quote_price": "150", "quote_unit": "箱", "spec_unit": "件", "items_per_box": "15", "cert_entity": "明光部件"},
        "files": {"quote": {"name": "smk.txt", "size": 19, "content_base64": b64}},
    })
    assert st2 == 200

    # Stop and restart server on SAME data_dir to verify true SQLite + file persistence
    srv.terminate()
    srv.wait(timeout=5)
    srv = start_server(port, data_dir)

    cdp_port = find_free_port()
    user_dir = tempfile.mkdtemp(prefix="collector_smoke_chrome_")
    chrome = None
    try:
        chrome = subprocess.Popen(
            [
                CHROME_PATH, "--headless=new", "--disable-gpu", "--no-first-run",
                "--no-default-browser-check", "--remote-allow-origins=*",
                f"--remote-debugging-port={cdp_port}", f"--user-data-dir={user_dir}",
                f"{base_url}/index.html#/case/PO-SMK-01",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        ws_url = None
        for _ in range(60):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=1).read())
                ws_url = [t["webSocketDebuggerUrl"] for t in tabs if t.get("type") == "page"][0]
                break
            except Exception:
                time.sleep(0.1)
        cdp = SimpleCDP(ws_url)
        try:
            cdp.call("Runtime.enable")
            cdp.wait_js("Boolean(document.getElementById('conflict-zero-banner')) && document.getElementById('detail-items').textContent.includes('smk.txt')")
            cdp.eval_js("document.getElementById('nav-compare').click();")
            cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"PO-SMK-01\"] .unit-price-cell'))")
            up = cdp.eval_js("document.querySelector('tr[data-case-id=\"PO-SMK-01\"] .unit-price-cell').textContent.trim()")
            assert up == "10.00", up
            summary = f"重启服务后PO-SMK-01完整保留|附件smk.txt可读|冲突=0|单件价={up}"
            print(json.dumps({"重开": summary}, ensure_ascii=False))
        finally:
            cdp.close()
    finally:
        if chrome:
            chrome.terminate()
            try:
                chrome.wait(timeout=5)
            except Exception:
                chrome.kill()
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()


if __name__ == "__main__":
    main()
