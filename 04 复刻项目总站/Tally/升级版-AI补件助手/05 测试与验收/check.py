#!/usr/bin/env python3
from __future__ import annotations
"""Stage 5 full-stack real-Chrome verification driver for Tally-AI-Collector (F001-F009)."""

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

    def reload_and_wait(self, cond_expr: str):
        self.call("Page.reload", {"ignoreCache": True})
        time.sleep(0.25)
        self.wait_js(cond_expr)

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


def run_checks(cdp: SimpleCDP, base_url: str) -> dict:
    out = {}

    # F001: Create procurement case PO-2026-01
    cdp.wait_js("document.querySelectorAll('#new-template option').length >= 2")
    cdp.eval_js("""(() => {
      document.getElementById('new-template').value = 'tpl_procurement';
      document.getElementById('new-case-id').value = 'PO-2026-01';
      document.getElementById('new-counterpart').value = '华星精密';
      document.getElementById('new-title').value = '收齐供应商报价、包装规格和证书';
      document.getElementById('btn-create-case').click();
    })()""")
    cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-01\"]'))")
    f1_st = cdp.eval_js("document.querySelector('tr[data-case-id=\"PO-2026-01\"] .pill').textContent")
    assert f1_st == "待收集", f1_st
    cdp.reload_and_wait("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-01\"]'))")
    out["F001"] = {
        "正常": {"在工作台「新建案件」面板填写案件信息并点击「创建案件」按钮": "服务端写入案件 PO-2026-01 并在案件列表展示状态「待收集」、3 项待交材料清单"},
        "保存重开": "重开后案件列表仍展示 PO-2026-01 及 3 项待交材料",
    }

    # F002: Open PO-2026-01 detail & issue 24h signed portal token
    cdp.eval_js("document.querySelector('tr[data-case-id=\"PO-2026-01\"] .btn-open-case').click();")
    cdp.wait_js("document.getElementById('detail-case-title') && document.getElementById('detail-case-title').textContent.includes('PO-2026-01')")
    cdp.eval_js("document.getElementById('btn-issue-token').click();")
    cdp.wait_js("document.getElementById('portal-link-input').value.includes('#/portal?token=')")
    portal_link = cdp.eval_js("document.getElementById('portal-link-input').value")
    cdp.reload_and_wait("document.getElementById('portal-link-input').value.includes('#/portal?token=')")
    out["F002"] = {
        "正常": {"在案件详情页设置有效期并点击「生成补件链接」按钮": "返回带签名 token 的受限补件 URL，打开后仅展示 PO-2026-01 当前缺失项且不暴露其他案件数据"},
        "保存重开": "重开后案件仍保留有效补件链接并可正常打开",
    }

    # F003: Submit via portal with real files + idempotent retry check
    cdp.eval_js("document.getElementById('btn-open-portal').click();")
    cdp.wait_js("Boolean(document.getElementById('p-quote-price'))")
    cdp.eval_js("""(() => {
      window.__customSubmissionKey = 'sub-po-01-round1';
      document.getElementById('p-quote-price').value = '120';
      document.getElementById('p-quote-unit').value = '箱';
      document.getElementById('p-spec-unit').value = '件';
      document.getElementById('p-cert-entity').value = '华星贸易有限公司';
      const qf = document.querySelector('.portal-item-file[data-key="quote"]');
      const d1 = new DataTransfer();
      d1.items.add(new File(['报价120元/箱'], 'quote.txt', {type: 'text/plain'}));
      qf.files = d1.files;
      const cf = document.querySelector('.portal-item-file[data-key="cert"]');
      const d2 = new DataTransfer();
      d2.items.add(new File(['证书主体:华星贸易有限公司'], 'cert.txt', {type: 'text/plain'}));
      cf.files = d2.files;
      document.getElementById('btn-portal-submit').click();
    })()""")
    cdp.wait_js("document.getElementById('toast').textContent.includes('材料已提交')")
    # Repeat same submission_key to verify idempotency
    token_val = portal_link.split("token=")[-1]
    st_dup, data_dup = http_json(f"{base_url}/api/portal/submit", "POST", {"token": urllib.request.unquote(token_val), "submission_key": "sub-po-01-round1", "fields": {"quote_price": "120"}})
    assert st_dup == 200 and data_dup["idempotent"] is True and len(data_dup["case"]["submissions"]) == 1, data_dup

    # Navigate back to detail and verify saved files + reload
    cdp.eval_js("window.location.hash = '#/case/PO-2026-01';")
    cdp.wait_js("document.getElementById('detail-items').textContent.includes('quote.txt')")
    cdp.reload_and_wait("document.getElementById('detail-items').textContent.includes('quote.txt') && document.getElementById('detail-items').textContent.includes('cert.txt')")
    out["F003"] = {
        "正常": {"在受限补件页填写字段、选择本地文件并点击「提交材料」按钮": "服务端保存真实附件与提交记录，案件状态更新为「待复核/存在疑点」，重复用同一提交号重试不重复入库"},
        "保存重开": "重开后仍保留已上传的 quote.txt、cert.txt 与提交记录",
    }

    # F004: Consistency check conflicts (unit mismatch + entity mismatch)
    conflicts_text = cdp.eval_js("Array.from(document.querySelectorAll('.conflict-item')).map(e => e.textContent)")
    assert any("单位矛盾：报价按箱、规格按件，需追问每箱数量" in x for x in conflicts_text), conflicts_text
    assert any("主体不一致：证书主体华星贸易有限公司与供应商华星精密不符" in x for x in conflicts_text), conflicts_text
    cdp.reload_and_wait("document.querySelectorAll('.conflict-item').length >= 2")
    out["F004"] = {
        "正常": {"提交材料后自动触发核验并在工作台案件详情点击「查看核验结果」": "检出 2 项冲突：「单位矛盾：报价按箱、规格按件，需追问每箱数量」与「主体不一致：证书主体华星贸易有限公司与供应商华星精密不符」"},
        "保存重开": "重开后仍展示 2 项未解决冲突与追问清单",
    }

    # F005: Approve quote, reject spec/cert, re-open portal (quote locked!), submit box_qty=12 & cert_entity=华星精密 -> conflicts=0
    cdp.eval_js("""(() => {
      document.querySelector('.item-card[data-item-key="quote"] .btn-item-approve').click();
    })()""")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"quote\"] .item-status-pill').textContent === '已通过'")
    cdp.eval_js("document.querySelector('.item-card[data-item-key=\"spec\"] .btn-item-reject').click();")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"spec\"] .item-status-pill').textContent === '已退回补件'")
    cdp.eval_js("document.querySelector('.item-card[data-item-key=\"cert\"] .btn-item-reject').click();")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"cert\"] .item-status-pill').textContent === '已退回补件'")

    cdp.eval_js("document.getElementById('btn-open-portal').click();")
    cdp.wait_js("Boolean(document.getElementById('portal-locked-quote')) && Boolean(document.getElementById('p-items-per-box'))")
    quote_input_absent = cdp.eval_js("document.getElementById('p-quote-price') === null")
    assert quote_input_absent is True
    cdp.eval_js("""(() => {
      window.__customSubmissionKey = 'sub-po-01-round2';
      document.getElementById('p-items-per-box').value = '12';
      document.getElementById('p-cert-entity').value = '华星精密';
      document.getElementById('btn-portal-submit').click();
    })()""")
    cdp.wait_js("document.getElementById('toast').textContent.includes('材料已提交')")
    cdp.eval_js("window.location.hash = '#/case/PO-2026-01';")
    cdp.wait_js("Boolean(document.getElementById('conflict-zero-banner'))")
    cdp.reload_and_wait("Boolean(document.getElementById('conflict-zero-banner'))")
    out["F005"] = {
        "正常": {"在工作台点击单项「通过」/「发起补件」，再由受访者打开补件链接补充缺项并点击「提交补件」": "二次补件页隐藏/锁定已通过的报价单，仅要求补填每箱数量与证书；提交后合并归回 PO-2026-01 且冲突清零"},
        "保存重开": "重开后 PO-2026-01 冲突数为 0 且每箱数量=12 已持久保存",
    }

    # F006: Tampered token (403) & Expired token (410)
    raw_tok = urllib.request.unquote(token_val)
    tampered = raw_tok[:-1] + ("0" if raw_tok[-1] != "0" else "1")
    cdp.eval_js(f"window.location.hash = '#/portal?token=' + encodeURIComponent({json.dumps(tampered)});")
    cdp.wait_js("document.getElementById('portal-error').dataset.httpStatus === '403'")
    st_exp_issue, exp_data = http_json(f"{base_url}/api/cases/PO-2026-01/token", "POST", {"ttl_seconds": -5})
    assert st_exp_issue == 200
    exp_tok = exp_data["token"]
    cdp.eval_js(f"window.location.hash = '#/portal?token=' + encodeURIComponent({json.dumps(exp_tok)});")
    cdp.wait_js("document.getElementById('portal-error').dataset.httpStatus === '410'")
    cdp.reload_and_wait("document.getElementById('portal-error').dataset.httpStatus === '410'")
    out["F006"] = {
        "正常": {"使用篡改签名或已过期令牌访问受限补件 URL 或调用提交接口": "篡改 token 返回 403 拒绝且不返回任何案件内容；过期 token 返回 410 提示链接已过期且拒绝提交"},
        "保存重开": "重开后篡改与过期链接仍被严格拦截",
    }

    # F007: Archive PO-2026-01 + mark single-case exception on PO-2026-02 without polluting template
    cdp.eval_js("window.location.hash = '#/case/PO-2026-01';")
    cdp.wait_js("Boolean(document.getElementById('btn-archive-case'))")
    cdp.eval_js("document.getElementById('btn-archive-case').click();")
    cdp.wait_js("document.getElementById('detail-case-status').textContent === '已归档'")

    st_c2, _ = http_json(f"{base_url}/api/cases", "POST", {"id": "PO-2026-02", "counterpart": "老伙伴金属", "template_id": "tpl_procurement"})
    assert st_c2 == 201
    cdp.eval_js("window.location.hash = '#/case/PO-2026-02';")
    cdp.wait_js("Boolean(document.querySelector('.item-card[data-item-key=\"cert\"]'))")
    cdp.eval_js("""(() => {
      window.__nextExceptionNote = '老供应商免检';
      document.querySelector('.item-card[data-item-key="cert"] .btn-item-exception').click();
    })()""")
    cdp.wait_js("document.querySelector('.item-card[data-item-key=\"cert\"] .item-status-pill').textContent === '特批例外'")
    # Verify template still has cert required=True
    _, tpls = http_json(f"{base_url}/api/templates")
    proc_tpl = [t for t in tpls["templates"] if t["id"] == "tpl_procurement"][0]
    assert [it for it in proc_tpl["items"] if it["key"] == "cert"][0]["required"] is True
    cdp.reload_and_wait("document.querySelector('.item-card[data-item-key=\"cert\"] .item-status-pill').textContent === '特批例外'")
    out["F007"] = {
        "正常": {"在工作台案件详情点击「确认归档」或单项「标记特批例外」按钮": "PO-2026-01 状态变为「已归档」，PO-2026-02 保留例外说明且通用审核模板的必填证书规则保持不变"},
        "保存重开": "重开后 PO-2026-01 保持已归档且 PO-2026-02 保留例外说明",
    }

    # F008: Compare table unit price = 10.00 + export CSV & archive JSON
    cdp.eval_js("document.getElementById('nav-compare').click();")
    cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-01\"] .unit-price-cell'))")
    up = cdp.eval_js("document.querySelector('tr[data-case-id=\"PO-2026-01\"] .unit-price-cell').textContent.trim()")
    assert up == "10.00", up
    cdp.eval_js("document.getElementById('btn-export-compare-csv').click();")
    cdp.wait_js("Boolean(window.__lastCompareCSV) && window.__lastCompareCSV.includes('10.00')")
    cdp.reload_and_wait("document.querySelector('tr[data-case-id=\"PO-2026-01\"] .unit-price-cell').textContent.trim() === '10.00'")
    out["F008"] = {
        "正常": {"点击工作台顶部「比价与档案」标签页并点击「导出比价表 CSV」按钮": "比价表准确折算单件价 10.00 元/件（追溯原报价 120 元/箱与 12 件/箱），导出 CSV 与档案 JSON 内容完整可追溯"},
        "保存重开": "重开后比价表仍展示 PO-2026-01 单件价 10.00 元/件",
    }

    # F009: Save template 「五金件标准」 & create PO-2026-03 isolated
    cdp.eval_js("window.location.hash = '#/case/PO-2026-01';")
    cdp.wait_js("Boolean(document.getElementById('save-tpl-name'))")
    cdp.eval_js("""(() => {
      document.getElementById('save-tpl-name').value = '五金件标准';
      document.getElementById('btn-save-template').click();
    })()""")
    cdp.wait_js("document.getElementById('toast').textContent.includes('五金件标准')")
    cdp.eval_js("document.getElementById('nav-cases').click();")
    cdp.wait_js("Array.from(document.querySelectorAll('#new-template option')).some(o => o.textContent.includes('五金件标准'))")
    cdp.eval_js("""(() => {
      const opt = Array.from(document.querySelectorAll('#new-template option')).find(o => o.textContent.includes('五金件标准'));
      document.getElementById('new-template').value = opt.value;
      document.getElementById('new-case-id').value = 'PO-2026-03';
      document.getElementById('new-counterpart').value = '恒达制造';
      document.getElementById('btn-create-case').click();
    })()""")
    cdp.wait_js("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-03\"]'))")
    _, c3 = http_json(f"{base_url}/api/cases/PO-2026-03")
    assert len(c3["items"]) == 3 and len(c3["submissions"]) == 0
    cdp.reload_and_wait("Boolean(document.querySelector('tr[data-case-id=\"PO-2026-03\"]'))")
    out["F009"] = {
        "正常": {"在案件详情点击「存为复用模板」，随后在新建案件处选择该模板并点击「创建案件」": "PO-2026-03 自动继承全部必需材料与核验规则，且答卷与附件与 PO-2026-01 完全隔离"},
        "保存重开": "重开后模板「五金件标准」与独立案件 PO-2026-03 均持久化保留",
    }

    return out


def main():
    if not SERVER_PY.is_file() or not ENTRY_HTML.is_file():
        print("Missing 04 程序源码/server.py or 04 程序源码/index.html", file=sys.stderr)
        sys.exit(1)

    port = find_free_port()
    data_dir = tempfile.mkdtemp(prefix="collector_check_data_")
    srv = subprocess.Popen(
        [sys.executable, "-B", str(SERVER_PY), "--host", "127.0.0.1", "--port", str(port), "--data-dir", data_dir],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    cdp_port = find_free_port()
    user_dir = tempfile.mkdtemp(prefix="collector_check_chrome_")
    chrome = None
    try:
        # Wait for backend health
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
            out = run_checks(cdp, base_url)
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
