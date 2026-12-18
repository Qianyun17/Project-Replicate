#!/usr/bin/env python3
from __future__ import annotations
"""Stage 6 independent new-sample real-browser driver for Local Tally (F001-F019).

Uses completely new inputs (distinct from Stage 2/5) and drives real headless
Google Chrome against 04 程序源码/index.html over loopback HTTP.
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


def run_independent(cdp: SimpleCDP, base_url: str) -> dict:
    out = {}

    def reset_app():
        cdp.eval_js("localStorage.clear(); window.location.hash = '#/build';")
        cdp.reload_and_wait("#title-input")

    # F001 new sample
    reset_app()
    cdp.eval_js("""(() => {
      const t = document.getElementById('title-input');
      const d = document.getElementById('desc-input');
      t.focus(); t.value = '供应商报价收集表'; t.dispatchEvent(new Event('input', {bubbles:true}));
      d.focus(); d.value = '请上传含税单价与质检证书'; d.dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    v1 = cdp.eval_js("({t: document.getElementById('title-input').value, d: document.getElementById('desc-input').value})")
    assert v1["t"] == "供应商报价收集表" and v1["d"] == "请上传含税单价与质检证书"
    out["F001"] = {"在表单标题与正文编辑区域键入文本并按 Enter 换行": f"标题={v1['t']}|说明={v1['d']}"}

    # F002 new sample (/email)
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/email';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      const lbl = document.querySelector('.block-row[data-block-type="email"] .block-label-input');
      lbl.value = '联系邮箱';
      lbl.dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    v2 = cdp.eval_js("document.querySelector('.block-row[data-block-type=\"email\"] .block-label-input').value")
    assert v2 == "联系邮箱"
    out["F002"] = {"在新行键入「/」打开斜杠命令菜单，输入块关键词后按 Enter 或点击对应块项": f"已插入email块:{v2}"}

    # F003 new sample (Delete temp block via handle)
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/number';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      const row = document.querySelector('.block-row[data-block-type="number"]');
      row.querySelector('.block-label-input').value = '临时箱数';
      row.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      row.querySelector('.block-handle').click();
      Array.from(document.querySelectorAll('.block-menu button')).find(b => b.textContent === 'Delete').click();
    })()""")
    v3 = cdp.eval_js("Array.from(document.querySelectorAll('.block-label-input')).map(x => x.value)")
    assert "临时箱数" not in v3 and "联系邮箱" in v3
    out["F003"] = {"悬停目标块左侧显示六点句柄（⋮⋮），点击句柄打开块菜单并点击「Delete」（或拖拽句柄调整位置）": "临时箱数已删除|保留联系邮箱"}

    # F004 new sample (Undo restores 临时箱数)
    cdp.eval_js("window.dispatchEvent(new KeyboardEvent('keydown', {key:'z', ctrlKey:true, bubbles:true}));")
    v4 = cdp.eval_js("Array.from(document.querySelectorAll('.block-label-input')).map(x => x.value)")
    assert "临时箱数" in v4
    out["F004"] = {"在编辑器聚焦状态下按下键盘快捷键「Cmd + Z」（macOS）或「Ctrl + Z」（Windows）": "撤销后恢复临时箱数"}

    # F005 new sample (/page + /thank)
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd; si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/short'); add('/page'); add('/short'); add('/thank');
      const ty = document.querySelector('.block-thank-input');
      ty.value = '报价资料已归档';
      ty.dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    v5 = cdp.eval_js("({pb: document.querySelectorAll('.block-row[data-block-type=\"page_break\"]').length, ty: document.querySelector('.block-thank-input').value})")
    assert v5["pb"] == 1 and v5["ty"] == "报价资料已归档"
    out["F005"] = {"在编辑区键入「/page」或「/thank」并按 Enter 确认插入": f"页数=2|感谢页={v5['ty']}"}

    # F006 new sample (/logic show/hide)
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd; si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/multiple');
      const mc = document.querySelector('.block-row[data-block-type="multiple_choice"]');
      mc.querySelector('.block-label-input').value = '报价单位';
      mc.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      mc.querySelector('.block-options-input').value = '按箱,按件';
      mc.querySelector('.block-options-input').dispatchEvent(new Event('input', {bubbles:true}));
      const mcId = mc.dataset.blockId;

      add('/number');
      const nb = document.querySelector('.block-row[data-block-type="number"]');
      nb.querySelector('.block-label-input').value = '每箱件数';
      nb.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      nb.querySelector('input[type="checkbox"]').click();
      const nbId = nb.dataset.blockId;

      add('/logic');
      const lg = document.querySelector('.block-row[data-block-type="logic"]');
      lg.querySelector('.logic-source').value = mcId;
      lg.querySelector('.logic-source').dispatchEvent(new Event('change', {bubbles:true}));
      lg.querySelector('.logic-compare').value = '按箱';
      lg.querySelector('.logic-compare').dispatchEvent(new Event('input', {bubbles:true}));
      lg.querySelector('.logic-target-block').value = nbId;
      lg.querySelector('.logic-target-block').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.12)
    v6 = cdp.eval_js("""(() => {
      const pick = (v) => Array.from(document.querySelectorAll('#preview-runner input[type="radio"]')).find(x => x.value === v).click();
      pick('按箱');
      const showBox = document.querySelectorAll('#preview-runner .runner-input').length === 1;
      pick('按件');
      const hideBox = document.querySelectorAll('#preview-runner .runner-input').length === 0;
      document.getElementById('btn-submit').click();
      return { showBox, hideBox, ok: Boolean(document.getElementById('thank-you-screen')) };
    })()""")
    assert v6["showBox"] and v6["hideBox"] and v6["ok"]
    out["F006"] = {"在题目下方键入「/logic」并按 Enter 插入条件逻辑块，随后在规则行选择条件字段、运算符与动作": "按箱显示每箱件数|按件隐藏且可提交"}

    # F007 new sample (Ctrl+Shift+L jump to page 2)
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd; si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/multiple');
      const mc = document.querySelector('.block-row[data-block-type="multiple_choice"]');
      mc.querySelector('.block-options-input').value = '直达第2页,留在本页';
      mc.querySelector('.block-options-input').dispatchEvent(new Event('input', {bubbles:true}));
      mc.click();
      const mcId = mc.dataset.blockId;
      window.dispatchEvent(new KeyboardEvent('keydown', {key:'L', ctrlKey:true, shiftKey:true, bubbles:true}));
      const lg = document.querySelector('.block-row[data-block-type="logic"]');
      lg.querySelector('.logic-source').value = mcId;
      lg.querySelector('.logic-source').dispatchEvent(new Event('change', {bubbles:true}));
      lg.querySelector('.logic-compare').value = '直达第2页';
      lg.querySelector('.logic-compare').dispatchEvent(new Event('input', {bubbles:true}));
      lg.querySelector('.logic-action').value = 'jump';
      lg.querySelector('.logic-action').dispatchEvent(new Event('change', {bubbles:true}));
      document.querySelector('.block-row[data-block-type="logic"] .logic-target-page').value = '2';
      document.querySelector('.block-row[data-block-type="logic"] .logic-target-page').dispatchEvent(new Event('input', {bubbles:true}));
      add('/page'); add('/short');
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.12)
    v7 = cdp.eval_js("""(() => {
      Array.from(document.querySelectorAll('#preview-runner input[type="radio"]')).find(x => x.value === '直达第2页').click();
      document.getElementById('btn-next-page').click();
      return document.getElementById('runner-page-indicator').textContent;
    })()""")
    assert "第 2 / 2 页" in v7
    out["F007"] = {"在输入块下方按下快捷键「Cmd + Shift + L」（macOS）或「Ctrl + Shift + L」（Windows）": "快捷键建规则并跳转至第 2 / 2 页"}

    # F008 & F009 new sample (vendor_code=SUP-88 + @vendor_code piping)
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd; si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/hidden');
      const hp = document.querySelector('.block-param-input');
      hp.value = 'vendor_code'; hp.dispatchEvent(new Event('input', {bubbles:true}));
      add('/short');
      document.querySelector('.block-label-input').value = '联系人';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      add('/thank');
      const ty = document.querySelector('.block-thank-input');
      ty.value = '供应商 @vendor_code 报价已登记';
      ty.dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-publish').click();
    })()""")
    cdp.navigate(f"{base_url}#/r/form-1?vendor_code=SUP-88", "#fill-runner .runner-input")
    v8_vis = cdp.eval_js("document.querySelectorAll('#fill-runner [data-field-id]').length")
    v9_msg = cdp.eval_js("""(() => {
      document.querySelector('#fill-runner .runner-input').value = '张经理';
      document.querySelector('#fill-runner .runner-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('#fill-runner #btn-submit').click();
      return document.getElementById('thank-you-message').textContent;
    })()""")
    v8_val = cdp.eval_js("JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].submissions[0].hidden.vendor_code")
    assert v8_vis == 1 and v8_val == "SUP-88" and v9_msg == "供应商 SUP-88 报价已登记"
    out["F008"] = {"在编辑器键入「/hidden」并命名参数，发布后由受访者打开带「?参数名=值」查询串的表单链接并提交": f"界面隐藏|答卷记录vendor_code={v8_val}"}
    out["F009"] = {"在文本块、题干或感谢页中键入「@」并在弹出列表中选择目标输入块或隐藏字段": v9_msg}

    # F010 new sample (箱数 * 12, 箱数=5 => 60)
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd; si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/number');
      document.querySelector('.block-label-input').value = '箱数';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      add('/calc');
      document.querySelector('.block-calc-var').value = 'pieces';
      document.querySelector('.block-calc-var').dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('.block-calc-formula').value = '箱数 * 12';
      document.querySelector('.block-calc-formula').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.12)
    v10 = cdp.eval_js("""(() => {
      const i = document.querySelector('#preview-runner .runner-input');
      i.value = '5'; i.dispatchEvent(new Event('input', {bubbles:true}));
      return document.getElementById('runner-calc-display').textContent;
    })()""")
    assert "pieces=60" in v10
    out["F010"] = {"在编辑区键入「/calc」创建计算变量并在条件逻辑中选择「Calculate」动作更新该变量": "pieces=60"}

    # F011 new sample (512 KB pdf ok, 12 MB pdf blocked)
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/file'; si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.12)
    v11 = cdp.eval_js("""(() => {
      const f1 = document.querySelector('#preview-runner .runner-file-input');
      const d1 = new DataTransfer();
      d1.items.add(new File([new Uint8Array(512 * 1024)], 'cert.pdf', {type: 'application/pdf'}));
      f1.files = d1.files; f1.dispatchEvent(new Event('change', {bubbles:true}));
      const ok = document.querySelector('#preview-runner .tag').textContent;
      const f2 = document.querySelector('#preview-runner .runner-file-input');
      const d2 = new DataTransfer();
      d2.items.add(new File([new Uint8Array(12 * 1024 * 1024)], 'big.pdf', {type: 'application/pdf'}));
      f2.files = d2.files; f2.dispatchEvent(new Event('change', {bubbles:true}));
      const err = document.querySelector('#preview-runner .field-error').textContent;
      return { ok, err };
    })()""")
    assert "cert.pdf" in v11["ok"] and "10 MB" in v11["err"]
    out["F011"] = {"编辑端键入「/file」插入上传块；填写端点击文件上传区域选择本地文件或拖入文件": "cert.pdf上传成功|12MB超限被拦截"}

    # F012 new sample (Dark + #059669)
    reset_app()
    cdp.eval_js("""(() => {
      document.getElementById('btn-customize').click();
      document.getElementById('style-theme').value = 'dark';
      document.getElementById('style-theme').dispatchEvent(new Event('change', {bubbles:true}));
      document.getElementById('style-accent').value = '#059669';
      document.getElementById('style-accent').dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    v12 = cdp.eval_js("({t: document.body.getAttribute('data-theme'), c: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()})")
    assert v12["t"] == "dark" and v12["c"].lower() == "#059669"
    out["F012"] = {"点击表单标题上方的「Customize」按钮并在侧边设计面板修改主题、颜色、字体或 Logo/封面设置": "theme=dark|accent=#059669"}

    # F013 new sample (Preview zero pollution)
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short'; si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.12)
    v13 = cdp.eval_js("""(() => {
      document.querySelector('#preview-runner .runner-input').value = '新预览值';
      document.querySelector('#preview-runner .runner-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('#preview-runner #btn-submit').click();
      return JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].submissions.length;
    })()""")
    assert v13 == 0
    out["F013"] = {"点击编辑器顶部操作栏的「Preview」按钮进入预览视图": "预览完成且正式答卷数=0"}

    # F014 & F015 new sample (Publish + Popup embed with transparentBackground)
    cdp.eval_js("document.getElementById('tab-build').click(); document.getElementById('btn-publish').click();")
    v14 = cdp.eval_js("document.getElementById('publish-status-tag').textContent")
    cdp.eval_js("""(() => {
      document.getElementById('tab-share').click();
      document.querySelector('input[name="embed-mode"][value="popup"]').click();
      document.getElementById('embed-transparent').click();
    })()""")
    time.sleep(0.1)
    v15 = cdp.eval_js("document.getElementById('embed-code').value")
    assert v14 == "已发布" and "data-tally-open" in v15 and "transparentBackground=1" in v15
    out["F014"] = {"点击表单编辑器右上角的「Publish」按钮": "状态=已发布|路径=#/r/form-1"}
    out["F015"] = {"点击顶部「Share」标签页，点击链接复制按钮或选择对应 Embed 类型并点击获取/复制嵌入代码按钮": "Popup嵌入代码含transparentBackground=1"}

    # F016 & F017 new sample (Required quote_id + 2 rows CSV + delete 1)
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short'; si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.querySelector('.block-label-input').value = '报价单号';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('.block-row input[type="checkbox"]').click();
      document.getElementById('btn-publish').click();
    })()""")
    cdp.navigate(f"{base_url}#/r/form-1", "#fill-runner .runner-input")
    v16 = cdp.eval_js("""(() => {
      document.querySelector('#fill-runner #btn-submit').click();
      const err = document.querySelector('#fill-runner .field-error').textContent;
      const i = document.querySelector('#fill-runner .runner-input');
      i.value = 'QT-901'; i.dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('#fill-runner #btn-submit').click();
      return { err, ok: Boolean(document.getElementById('thank-you-screen')) };
    })()""")
    assert "必填" in v16["err"] and v16["ok"]
    cdp.reload_and_wait("#fill-runner .runner-input")
    cdp.eval_js("""(() => {
      const i = document.querySelector('#fill-runner .runner-input');
      i.value = 'QT-902'; i.dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('#fill-runner #btn-submit').click();
      document.getElementById('tab-submissions').click();
    })()""")
    time.sleep(0.12)
    v17 = cdp.eval_js("""(() => {
      document.getElementById('btn-download-csv').click();
      const csv = window.__lastDownloadedCSV || '';
      document.querySelector('.btn-delete-sub').click();
      const left = document.querySelectorAll('#submissions-table-wrap tbody tr').length;
      return { hasBoth: csv.includes('QT-901') && csv.includes('QT-902'), left };
    })()""")
    assert v17["hasBoth"] and v17["left"] == 1
    out["F016"] = {"在已发布表单页面填写内容后点击底部「Submit」按钮": "空值被拦|补填QT-901提交成功"}
    out["F017"] = {"点击表单顶部「Submissions」标签页，点击「Download CSV」按钮导出，或在目标记录行操作菜单点击删除": "CSV含QT-901与QT-902|删除后剩1条"}

    # F018 new sample (Manual Close form with custom message)
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short'; si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.getElementById('btn-publish').click();
      document.getElementById('tab-settings').click();
    })()""")
    time.sleep(0.1)
    cdp.eval_js("""(() => {
      document.getElementById('set-closed').checked = true;
      document.getElementById('set-closed-msg').value = '招标已截止';
      document.getElementById('btn-save-settings').click();
    })()""")
    cdp.navigate(f"{base_url}#/r/form-1", "#access-gate-message")
    v18 = cdp.eval_js("document.getElementById('access-gate-message').textContent")
    assert v18 == "招标已截止"
    out["F018"] = {"进入表单顶部「Settings」标签页，在 Access 区域切换对应开关并填写上限/日期/密码/关闭提示后保存": f"手动关闭生效|提示={v18}"}

    # F019 new sample (Normalized case-insensitive duplicate block)
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/email'; si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.getElementById('btn-publish').click();
      document.getElementById('tab-settings').click();
    })()""")
    time.sleep(0.1)
    cdp.eval_js("""(() => {
      const fid = JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].blocks[0].id;
      document.getElementById('set-prevent-dup').checked = true;
      document.getElementById('set-unique-field').value = fid;
      document.getElementById('btn-save-settings').click();
    })()""")
    cdp.navigate(f"{base_url}#/r/form-1", "#fill-runner .runner-input")
    cdp.eval_js("""(() => {
      const i = document.querySelector('#fill-runner .runner-input');
      i.value = 'buyer@acme.test'; i.dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('#fill-runner #btn-submit').click();
    })()""")
    cdp.reload_and_wait("#fill-runner .runner-input")
    v19 = cdp.eval_js("""(() => {
      const i = document.querySelector('#fill-runner .runner-input');
      i.value = ' BUYER@ACME.TEST '; i.dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('#fill-runner #btn-submit').click();
      return {
        dup: Boolean(document.getElementById('duplicate-error-screen')),
        cnt: JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].submissions.length
      };
    })()""")
    assert v19["dup"] and v19["cnt"] == 1
    out["F019"] = {"进入「Settings」标签页 Access 区域，开启「Prevent duplicate submissions」开关并选择去重字段": "大小写空格变体重复提交被拦截|总数=1"}

    return out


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
    user_dir = tempfile.mkdtemp(prefix="tally_indep_chrome_")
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
            out = run_independent(cdp, base_url)
        finally:
            cdp.close()
        print(json.dumps(out, ensure_ascii=False))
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
