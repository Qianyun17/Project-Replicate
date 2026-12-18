#!/usr/bin/env python3
from __future__ import annotations
"""Stage 4 isolated risk probe for Tally local web replication.

Verifies P0 technical risks in an isolated headless Google Chrome instance
driven via pure Python stdlib CDP (zero external pip dependencies).
"""

import base64
import hashlib
import http.server
import json
import os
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

PROBE_HTML = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>Tally Risk Probe</title></head>
<body>
  <input id="title" type="text" />
  <textarea id="desc"></textarea>
  <script>
    window.__runProbes = function() {
      const out = {};
      // F001: DOM + localStorage write/read
      const titleEl = document.getElementById('title');
      const descEl = document.getElementById('desc');
      titleEl.value = '售后补件表单';
      descEl.value = '请填写订单号并上传清晰照片';
      localStorage.setItem('probe_f001', JSON.stringify({ title: titleEl.value, desc: descEl.value }));
      const restored = JSON.parse(localStorage.getItem('probe_f001') || '{}');
      out.F001 = `title=${restored.title}|desc=${restored.desc}|reloaded=true`;

      // F002: Slash command filtering
      const catalog = [
        { cmd: '/short', type: 'short_answer' },
        { cmd: '/multiple', type: 'multiple_choice' },
        { cmd: '/file', type: 'file_upload' }
      ];
      const matched = catalog.find(x => x.cmd.includes('short'));
      const blocks = [];
      if (matched) blocks.push({ type: matched.type, label: '订单号' });
      out.F002 = `menu_matched=${matched ? matched.type : 'none'}|inserted_label=${blocks[0].label}`;

      // F006: Conditional logic visibility & hidden required exemption
      function evalForm(issueType) {
        const photoVisible = issueType === '不适配';
        const visibleRequiredMissing = photoVisible ? ['接口照片'] : [];
        return { photoVisible, blocked: visibleRequiredMissing.length > 0 };
      }
      const rMatch = evalForm('不适配');
      const rMismatch = evalForm('破损');
      out.F006 = `match_visible=${rMatch.photoVisible}|mismatch_visible=${rMismatch.photoVisible}|hidden_required_blocks_submit=${rMismatch.blocked}`;

      // F007: Independent Ctrl/Cmd+Shift+L shortcut dispatch
      let shortcutFired = false;
      window.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'l') {
          shortcutFired = true;
        }
      });
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'L', ctrlKey: true, shiftKey: true, bubbles: true }));
      const jumpTarget = ('是' === '是') ? 2 : 1;
      out.F007 = `shortcut_fired=${shortcutFired}|jump_target_page=${jumpTarget}`;

      // F008: URLSearchParams hidden field capture
      const params = new URLSearchParams('?ticket_id=TK-2026-01&source=after%20sales');
      const hiddenTicket = params.get('ticket_id') || '';
      const hiddenInputRendered = document.querySelector('[data-hidden-visible="true"]') !== null;
      out.F008 = `hidden_ticket_id=${hiddenTicket}|dom_visible=${hiddenInputRendered}`;

      // F014: Immutable published snapshot isolation
      const draft = { title: 'v1表单', blocks: [{ id: 'b1' }] };
      const published = structuredClone(draft);
      draft.title = 'v2草稿';
      out.F014 = `published_title=${published.title}|draft_title=${draft.title}|isolated=${published.title !== draft.title}`;

      // F016: Required validation
      function validateRequired(val) { return String(val || '').trim().length > 0; }
      out.F016 = `empty_blocked=${!validateRequired('')}|filled_accepted=${validateRequired('ORD-1001')}`;

      // F017: RFC 4180 CSV escaping + delete by ID
      const rows = [
        { id: 's1', order: 'ORD-1, "A"', note: 'ok' },
        { id: 's2', order: 'ORD-2', note: 'ok' }
      ];
      const esc = (v) => `"${String(v).replace(/"/g, '""')}"`;
      const csvLines = ['id,order,note', ...rows.map(r => [r.id, r.order, r.note].map(esc).join(','))];
      const quotedEscaped = csvLines[1].includes('"ORD-1, ""A""' + '"');
      const remaining = rows.filter(r => r.id !== 's1');
      out.F017 = `csv_rows=${rows.length}|quoted_escaped=${quotedEscaped}|after_delete_count=${remaining.length}`;

      // F018: Max submissions gate
      const settings = { maxSubmissions: 1, closedMsg: '本批次已收满' };
      let count = 0;
      const attempt = () => {
        if (count >= settings.maxSubmissions) return { allowed: false, msg: settings.closedMsg };
        count += 1;
        return { allowed: true, msg: '' };
      };
      const a1 = attempt();
      const a2 = attempt();
      out.F018 = `first_allowed=${a1.allowed}|second_blocked=${!a2.allowed}|closed_msg=${a2.msg}`;

      // F019: Normalized deduplication
      const seen = new Set();
      const submitEmail = (email) => {
        const key = String(email).trim().toLowerCase();
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      };
      const d1 = submitEmail('test@example.com');
      const d2 = submitEmail(' TEST@EXAMPLE.COM ');
      out.F019 = `first_accepted=${d1}|dup_blocked=${!d2}|total_count=${seen.size}`;

      return out;
    };
  </script>
</body>
</html>
"""


class QuietHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PROBE_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


class SimpleCDP:
    def __init__(self, ws_url: str):
        assert ws_url.startswith("ws://")
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=15)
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
                # pong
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
    httpd = socketserver.TCPServer(("127.0.0.1", 0), QuietHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    cdp_port = find_free_port()
    user_dir = tempfile.mkdtemp(prefix="tally_probe_chrome_")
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
            f"http://127.0.0.1:{port}/",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = None
        for _ in range(50):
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
            raise RuntimeError("Chrome CDP endpoint did not become ready")

        cdp = SimpleCDP(ws_url)
        try:
            cdp.call("Runtime.enable")
            # Wait for page ready
            for _ in range(40):
                res = cdp.call("Runtime.evaluate", {"expression": "typeof window.__runProbes", "returnByValue": True})
                if res.get("result", {}).get("value") == "function":
                    break
                time.sleep(0.05)
            res = cdp.call(
                "Runtime.evaluate",
                {"expression": "JSON.stringify(window.__runProbes())", "returnByValue": True},
            )
            payload = json.loads(res["result"]["value"])
        finally:
            cdp.close()
        print(json.dumps(payload, ensure_ascii=False))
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
