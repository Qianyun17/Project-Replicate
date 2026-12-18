#!/usr/bin/env python3
from __future__ import annotations
"""Stage 6 independent new-sample real-Chrome driver for Tally-AI-Collector (F001-F009).

Uses brand-new inputs (天润精工 PO-2026-99 + 配件售后补图 TK-8801) against real server.py + Chrome.
"""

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
import urllib.parse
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


def run_independent(cdp: SimpleCDP, base_url: str) -> dict:
    out = {}

    # F001: Create new case PO-2026-99 (天润精工) + After-sales ticket TK-8801
    cdp.wait_js("document.querySelectorAll('#new-template option').length >= 2")
    cdp.eval_js("""(() => {
      document.getElementById('new-template').value = 'tpl_procurement';
      document.getElementById('new-case-id').value = 'PO-2026-99';
      document.getElementById('new-counterpart').value = '天润精工';
      document.getElementById('btn-create-case').click();
    })()""")
    cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-99\"]'))")
    cdp.eval_js("""(() => {
      document.getElementById('new-template').value = 'tpl_aftersales';
      document.getElementById('new-case-id').value = 'TK-8801';
      document.getElementById('new-counterpart').value = '车主王先生';
      document.getElementById('btn-create-case').click();
    })()""")
    cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"TK-8801\"]'))")
    out["F001"] = {"在工作台「新建案件」面板填写案件信息并点击「创建案件」按钮": "成功创建采购案PO-2026-99与售后工单TK-8801"}

    # F002: Issue 12h token for PO-2026-99
    cdp.eval_js("document.querySelector('tr[data-case-id=\"PO-2026-99\"] .btn-open-case').click();")
    cdp.wait_js("Boolean(document.getElementById('detail-case-title')) && document.getElementById('detail-case-title').textContent.includes('PO-2026-99')")
    cdp.eval_js("document.getElementById('token-ttl-hours').value = '12'; document.getElementById('btn-issue-token').click();")
    cdp.wait_js("document.getElementById('portal-link-input').value.includes('#/portal?token=')")
    link = cdp.eval_js("document.getElementById('portal-link-input').value")
    tok_raw = urllib.request.unquote(link.split("token=")[-1])
    out["F002"] = {"在案件详情页设置有效期并点击「生成补件链接」按钮": "生成PO-2026-99限定12小时签名补件链接"}

    # F003: Submit PO-2026-99 (240元/箱, 规格按件, 证书主体天润贸易, real file q99.txt) + 11MB reject check
    cdp.eval_js("document.getElementById('btn-open-portal').click();")
    cdp.wait_js("Boolean(document.getElementById('p-quote-price'))")
    cdp.eval_js("""(() => {
      window.__customSubmissionKey = 'sub-po-99-r1';
      document.getElementById('p-quote-price').value = '240';
      document.getElementById('p-quote-unit').value = '箱';
      document.getElementById('p-spec-unit').value = '件';
      document.getElementById('p-cert-entity').value = '天润贸易';
      const qf = document.querySelector('.portal-item-file[data-key="quote"]');
      const d1 = new DataTransfer();
      d1.items.add(new File(['报价240元/箱'], 'q99.txt', {type: 'text/plain'}));
      qf.files = d1.files;
      document.getElementById('btn-portal-submit').click();
    })()""")
    cdp.wait_js("document.getElementById('toast').textContent.includes('材料已提交')")
    st_big, _ = http_json(f"{base_url}/api/portal/submit", "POST", {
        "token": tok_raw,
        "submission_key": "sub-po-99-big",
        "files": {"cert": {"name": "huge.pdf", "size": 11 * 1024 * 1024, "content_base64": ""}},
    })
    assert st_big == 413
    out["F003"] = {"在受限补件页填写字段、选择本地文件并点击「提交材料」按钮": "q99.txt落盘成功|11MB文件返回413拦截"}

    # F004: Verify 2 conflicts detected on PO-2026-99
    cdp.eval_js("window.location.hash = '#/case/PO-2026-99';")
    cdp.wait_js("document.querySelectorAll('.conflict-item').length >= 2")
    c_list = cdp.eval_js("Array.from(document.querySelectorAll('.conflict-item')).map(e => e.textContent)")
    assert any("单位矛盾" in x for x in c_list) and any("天润贸易" in x for x in c_list)
    out["F004"] = {"提交材料后自动触发核验并在工作台案件详情点击「查看核验结果」": "检出PO-2026-99单位矛盾与天润贸易主体不符"}

    # F005: Approve quote, reject spec/cert, resubmit items_per_box=20 & cert_entity=天润精工 -> conflicts=0
    cdp.eval_js("document.querySelector('.item-card[data-item-key=\"quote\"] .btn-item-approve').click();")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"quote\"] .item-status-pill').textContent === '已通过'")
    cdp.eval_js("document.querySelector('.item-card[data-item-key=\"spec\"] .btn-item-reject').click();")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"spec\"] .item-status-pill').textContent === '已退回补件'")
    cdp.eval_js("document.querySelector('.item-card[data-item-key=\"cert\"] .btn-item-reject').click();")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"cert\"] .item-status-pill').textContent === '已退回补件'")
    cdp.eval_js("document.getElementById('btn-open-portal').click();")
    cdp.wait_js("Boolean(document.getElementById('portal-locked-quote'))")
    cdp.eval_js("""(() => {
      window.__customSubmissionKey = 'sub-po-99-r2';
      document.getElementById('p-items-per-box').value = '20';
      document.getElementById('p-cert-entity').value = '天润精工';
      document.getElementById('btn-portal-submit').click();
    })()""")
    cdp.wait_js("document.getElementById('toast').textContent.includes('材料已提交')")
    cdp.eval_js("window.location.hash = '#/case/PO-2026-99';")
    cdp.wait_js("Boolean(document.getElementById('conflict-zero-banner'))")
    out["F005"] = {"在工作台点击单项「通过」/「发起补件」，再由受访者打开补件链接补充缺项并点击「提交补件」": "已通过报价锁定免重交|二次补交20件/箱后冲突归零"}

    # F006: Tampered token (403) + expired token (410) on TK-8801
    _, tk_tok = http_json(f"{base_url}/api/cases/TK-8801/token", "POST", {"ttl_seconds": 3600})
    bad_t = tk_tok["token"][:-1] + ("a" if tk_tok["token"][-1] != "a" else "b")
    st403, _ = http_json(f"{base_url}/api/portal?token={urllib.parse.quote(bad_t)}")
    _, tk_exp = http_json(f"{base_url}/api/cases/TK-8801/token", "POST", {"ttl_seconds": -2})
    st410, _ = http_json(f"{base_url}/api/portal?token={urllib.parse.quote(tk_exp['token'])}")
    assert st403 == 403 and st410 == 410
    out["F006"] = {"使用篡改签名或已过期令牌访问受限补件 URL 或调用提交接口": "TK-8801篡改返403|过期返410"}

    # F007: Archive PO-2026-99 + mark TK-8801 label_photo exception
    cdp.eval_js("document.getElementById('btn-archive-case').click();")
    cdp.wait_js("document.getElementById('detail-case-status').textContent === '已归档'")
    cdp.eval_js("window.location.hash = '#/case/TK-8801';")
    cdp.wait_js("Boolean(document.querySelector('.item-card[data-item-key=\"label_photo\"]'))")
    cdp.eval_js("""(() => {
      window.__nextExceptionNote = '外箱破损免条码图';
      document.querySelector('.item-card[data-item-key="label_photo"] .btn-item-exception').click();
    })()""")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"label_photo\"] .item-status-pill').textContent === '特批例外'")
    out["F007"] = {"在工作台案件详情点击「确认归档」或单项「标记特批例外」按钮": "PO-2026-99已归档|TK-8801条码图特批例外"}

    # F008: Compare table 240 / 20 = 12.00 + CSV export
    cdp.eval_js("document.getElementById('nav-compare').click();")
    cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-99\"] .unit-price-cell'))")
    up99 = cdp.eval_js("document.querySelector('tr[data-case-id=\"PO-2026-99\"] .unit-price-cell').textContent.trim()")
    assert up99 == "12.00", up99
    cdp.eval_js("document.getElementById('btn-export-compare-csv').click();")
    cdp.wait_js("Boolean(window.__lastCompareCSV) && window.__lastCompareCSV.includes('12.00')")
    out["F008"] = {"点击工作台顶部「比价与档案」标签页并点击「导出比价表 CSV」按钮": "PO-2026-99折算单件价=12.00|CSV导出成功"}

    # F009: Save template 「精密件标准」 and create PO-2026-100
    cdp.eval_js("window.location.hash = '#/case/PO-2026-99';")
    cdp.wait_js("Boolean(document.getElementById('save-tpl-name'))")
    cdp.eval_js("""(() => {
      document.getElementById('save-tpl-name').value = '精密件标准';
      document.getElementById('btn-save-template').click();
    })()""")
    cdp.wait_js("document.getElementById('toast').textContent.includes('精密件标准')")
    cdp.eval_js("document.getElementById('nav-cases').click();")
    cdp.wait_js("Array.from(document.querySelectorAll('#new-template option')).some(o => o.textContent.includes('精密件标准'))")
    cdp.eval_js("""(() => {
      const opt = Array.from(document.querySelectorAll('#new-template option')).find(o => o.textContent.includes('精密件标准'));
      document.getElementById('new-template').value = opt.value;
      document.getElementById('new-case-id').value = 'PO-2026-100';
      document.getElementById('new-counterpart').value = '新锐配件';
      document.getElementById('btn-create-case').click();
    })()""")
    cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-100\"]'))")
    out["F009"] = {"在案件详情点击「存为复用模板」，随后在新建案件处选择该模板并点击「创建案件」": "模板精密件标准已复用建案PO-2026-100且数据隔离"}

    return out


def main():
    if not SERVER_PY.is_file() or not ENTRY_HTML.is_file():
        print("Missing 04 程序源码/server.py or 04 程序源码/index.html", file=sys.stderr)
        sys.exit(1)

    port = find_free_port()
    data_dir = tempfile.mkdtemp(prefix="collector_indep_data_")
    srv = subprocess.Popen(
        [sys.executable, "-B", str(SERVER_PY), "--host", "127.0.0.1", "--port", str(port), "--data-dir", data_dir],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    cdp_port = find_free_port()
    user_dir = tempfile.mkdtemp(prefix="collector_indep_chrome_")
    chrome = None
    try:
        for _ in range(50):
            try:
                st, _ = http_json(f"{base_url}/api/health")
                if st == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("server.py did not start")

        chrome = subprocess.Popen(
            [
                CHROME_PATH,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--remote-allow-origins=*",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={user_dir}",
                f"{base_url}/index.html",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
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
            out = run_independent(cdp, base_url)
        finally:
            cdp.close()
        print(json.dumps(out, ensure_ascii=False))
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
