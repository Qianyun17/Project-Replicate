#!/usr/bin/env python3
from __future__ import annotations
"""Stage 7 clean-copy smoke & reopen verification driver for Local Tally.

Launches 04 程序源码/index.html in a clean headless Google Chrome profile,
creates two isolated forms, publishes and submits form-1 with a hidden URL param,
reloads the page, and verifies full persistence and multi-form isolation.
"""

import base64
import functools
import http.server
import json
import os
import pathlib
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SRC_DIR = pathlib.Path("04 程序源码")
ENTRY_HTML = SRC_DIR / "index.html"


class QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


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

    def wait_ready(self, selector: str = "#title-input", timeout: float = 10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.eval_js(f"Boolean(document.querySelector({json.dumps(selector)}))"):
                return
            time.sleep(0.05)
        raise RuntimeError(f"Timed out waiting for {selector}")

    def reload_and_wait(self, selector: str = "#title-input"):
        self.call("Page.reload", {"ignoreCache": True})
        time.sleep(0.25)
        self.wait_ready(selector)

    def navigate(self, url: str, selector: str = "#main-container"):
        self.call("Page.navigate", {"url": url})
        time.sleep(0.25)
        self.wait_ready(selector)

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    if not ENTRY_HTML.is_file():
        print("Missing entry HTML: 04 程序源码/index.html", file=sys.stderr)
        sys.exit(1)

    handler = functools.partial(QuietStaticHandler, directory=str(SRC_DIR.resolve()))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{port}/index.html"

    cdp_port = find_free_port()
    user_dir = tempfile.mkdtemp(prefix="tally_smoke_chrome_")
    proc = subprocess.Popen(
        [
            CHROME_PATH,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--remote-allow-origins=*",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_dir}",
            base_url,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=1) as resp:
                    tabs = json.loads(resp.read().decode("utf-8"))
                    for tab in tabs:
                        if tab.get("type") == "page" and tab.get("webSocketDebuggerUrl"):
                            ws_url = tab["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.1)
        if not ws_url:
            raise RuntimeError("Chrome CDP did not start")

        cdp = SimpleCDP(ws_url)
        try:
            cdp.call("Runtime.enable")
            cdp.call("Page.enable")
            cdp.wait_ready("#title-input")

            # Build form-1
            cdp.eval_js("""(() => {
              localStorage.clear();
              window.location.hash = '#/build';
            })()""")
            cdp.reload_and_wait("#title-input")
            cdp.eval_js("""(() => {
              const t = document.getElementById('title-input');
              t.value = '烟测主表'; t.dispatchEvent(new Event('input', {bubbles:true}));
              const add = (cmd) => {
                const si = document.getElementById('slash-input');
                si.value = cmd; si.dispatchEvent(new Event('input', {bubbles:true}));
                si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
              };
              add('/hidden');
              const hp = document.querySelector('.block-param-input');
              hp.value = 'batch'; hp.dispatchEvent(new Event('input', {bubbles:true}));
              add('/short');
              document.querySelector('.block-label-input').value = '编号';
              document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
              document.getElementById('btn-publish').click();
            })()""")

            # Submit form-1 with ?batch=B07
            cdp.navigate(f"{base_url}#/r/form-1?batch=B07", "#fill-runner .runner-input")
            cdp.eval_js("""(() => {
              const i = document.querySelector('#fill-runner .runner-input');
              i.value = 'SMK-01'; i.dispatchEvent(new Event('input', {bubbles:true}));
              document.querySelector('#fill-runner #btn-submit').click();
            })()""")

            # Create second isolated form
            cdp.eval_js("""(() => {
              document.getElementById('btn-new-form').click();
              const t = document.getElementById('title-input');
              t.value = '独立隔离表'; t.dispatchEvent(new Event('input', {bubbles:true}));
            })()""")

            # Full page reload & readback both forms
            cdp.reload_and_wait("#title-input")
            state = cdp.eval_js("""(() => {
              const ws = JSON.parse(localStorage.getItem('tally_local_workspace_v1'));
              const f1 = ws.forms.find(f => f.id === 'form-1');
              const f2 = ws.forms.find(f => f.id === 'form-2');
              return {
                f1Title: f1.title,
                f1Status: f1.status,
                f1Subs: f1.submissions.length,
                f1Batch: f1.submissions[0].hidden.batch,
                f2Title: f2.title,
                f2Subs: f2.submissions.length
              };
            })()""")
            assert state["f1Title"] == "烟测主表"
            assert state["f1Status"] == "published"
            assert state["f1Subs"] == 1
            assert state["f1Batch"] == "B07"
            assert state["f2Title"] == "独立隔离表" and state["f2Subs"] == 0

            summary = f"主表标题={state['f1Title']}|已发布|答卷数={state['f1Subs']}|batch={state['f1Batch']}|二表隔离={state['f2Title']}"
            print(json.dumps({"重开": summary}, ensure_ascii=False))
        finally:
            cdp.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    main()
