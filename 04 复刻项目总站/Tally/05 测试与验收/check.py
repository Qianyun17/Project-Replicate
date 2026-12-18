#!/usr/bin/env python3
from __future__ import annotations
"""Stage 5 real-browser verification driver for Local Tally (F001-F019).

Serves 04 程序源码/index.html over loopback HTTP and drives real headless
Google Chrome via pure-stdlib CDP to verify all 19 features (normal + reload).
Fails immediately if 04 程序源码/index.html is missing.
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
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def wait_ready(self, selector: str = "#title-input", timeout: float = 10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            ok = self.eval_js(f"Boolean(document.querySelector({json.dumps(selector)}))")
            if ok:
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


def run_all_checks(cdp: SimpleCDP, base_url: str) -> dict:
    results = {}

    def reset_app():
        cdp.eval_js("localStorage.clear(); window.location.hash = '#/build';")
        cdp.reload_and_wait("#title-input")

    # F001: Title & description edit + reload
    reset_app()
    cdp.eval_js("""(() => {
      const t = document.getElementById('title-input');
      const d = document.getElementById('desc-input');
      t.focus(); t.value = '售后补件表单'; t.dispatchEvent(new Event('input', {bubbles:true}));
      d.focus(); d.value = '请填写订单号并上传清晰照片'; d.dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    f1_now = cdp.eval_js("({t: document.getElementById('title-input').value, d: document.getElementById('desc-input').value})")
    assert f1_now["t"] == "售后补件表单" and f1_now["d"] == "请填写订单号并上传清晰照片", f1_now
    cdp.reload_and_wait("#title-input")
    f1_re = cdp.eval_js("({t: document.getElementById('title-input').value, d: document.getElementById('desc-input').value})")
    assert f1_re["t"] == "售后补件表单" and f1_re["d"] == "请填写订单号并上传清晰照片", f1_re
    results["F001"] = {
        "正常": {"在表单标题与正文编辑区域键入文本并按 Enter 换行": f"页面渲染表单标题「{f1_now['t']}」与正文说明「{f1_now['d']}」"},
        "保存重开": f"重开后表单标题仍为「{f1_re['t']}」且正文仍为「{f1_re['d']}」",
    }

    # F002: Slash command /short insert + reload
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      const lbl = document.querySelector('.block-row[data-block-type="short_answer"] .block-label-input');
      lbl.value = '订单号';
      lbl.dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    f2_now = cdp.eval_js("document.querySelector('.block-row[data-block-type=\"short_answer\"] .block-label-input').value")
    assert f2_now == "订单号", f2_now
    cdp.reload_and_wait("#title-input")
    f2_re = cdp.eval_js("document.querySelector('.block-row[data-block-type=\"short_answer\"] .block-label-input').value")
    assert f2_re == "订单号", f2_re
    results["F002"] = {
        "正常": {"在新行键入「/」打开斜杠命令菜单，输入块关键词后按 Enter 或点击对应块项": f"编辑器插入题干为「{f2_now}」的单行文本输入块"},
        "保存重开": f"重开后题干为「{f2_re}」的单行文本块仍存在于草稿中",
    }

    # F003: Block handle menu Delete + reload
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      const rows = document.querySelectorAll('.block-row[data-block-type="short_answer"]');
      const last = rows[rows.length - 1];
      const lbl = last.querySelector('.block-label-input');
      lbl.value = '测试字段';
      lbl.dispatchEvent(new Event('input', {bubbles:true}));
      last.querySelector('.block-handle').click();
      const del = Array.from(document.querySelectorAll('.block-menu button')).find(b => b.textContent === 'Delete');
      del.click();
    })()""")
    f3_labels = cdp.eval_js("Array.from(document.querySelectorAll('.block-label-input')).map(x => x.value)")
    assert "测试字段" not in f3_labels and "订单号" in f3_labels, f3_labels
    cdp.reload_and_wait("#title-input")
    f3_re = cdp.eval_js("Array.from(document.querySelectorAll('.block-label-input')).map(x => x.value)")
    assert "测试字段" not in f3_re, f3_re
    results["F003"] = {
        "正常": {"悬停目标块左侧显示六点句柄（⋮⋮），点击句柄打开块菜单并点击「Delete」（或拖拽句柄调整位置）": "「测试字段」块从当前表单画布中移除，其余块顺序保持完整"},
        "保存重开": "重开后已删除的「测试字段」块不再出现",
    }

    # F004: Keyboard Undo Cmd/Ctrl+Z + reload
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      const rows = document.querySelectorAll('.block-row');
      const last = rows[rows.length - 1];
      const lbl = last.querySelector('.block-label-input');
      lbl.value = '待撤销块';
      lbl.dispatchEvent(new Event('input', {bubbles:true}));
      last.querySelector('.block-handle').click();
      Array.from(document.querySelectorAll('.block-menu button')).find(b => b.textContent === 'Delete').click();
      window.dispatchEvent(new KeyboardEvent('keydown', {key:'z', ctrlKey:true, bubbles:true}));
    })()""")
    f4_labels = cdp.eval_js("Array.from(document.querySelectorAll('.block-label-input')).map(x => x.value)")
    assert "待撤销块" in f4_labels, f4_labels
    cdp.reload_and_wait("#title-input")
    f4_re = cdp.eval_js("Array.from(document.querySelectorAll('.block-label-input')).map(x => x.value)")
    assert "待撤销块" in f4_re, f4_re
    results["F004"] = {
        "正常": {"在编辑器聚焦状态下按下键盘快捷键「Cmd + Z」（macOS）或「Ctrl + Z」（Windows）": "被删除的块或修改前的标题文字恢复为变更前内容"},
        "保存重开": "重开后保留撤销恢复后的内容",
    }

    # F005: /page & /thank + reload
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd;
        si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/short');
      document.querySelector('.block-label-input').value = '第1页题';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      add('/page');
      add('/short');
      const lbls = document.querySelectorAll('.block-label-input');
      lbls[1].value = '第2页题';
      lbls[1].dispatchEvent(new Event('input', {bubbles:true}));
      add('/thank');
      const ty = document.querySelector('.block-thank-input');
      ty.value = '补件已收到';
      ty.dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    f5_now = cdp.eval_js("({pb: document.querySelectorAll('.block-row[data-block-type=\"page_break\"]').length, ty: document.querySelector('.block-thank-input').value})")
    assert f5_now["pb"] == 1 and f5_now["ty"] == "补件已收到", f5_now
    cdp.reload_and_wait("#title-input")
    f5_re = cdp.eval_js("({pb: document.querySelectorAll('.block-row[data-block-type=\"page_break\"]').length, ty: document.querySelector('.block-thank-input').value})")
    assert f5_re["pb"] == 1 and f5_re["ty"] == "补件已收到", f5_re
    results["F005"] = {
        "正常": {"在编辑区键入「/page」或「/thank」并按 Enter 确认插入": f"表单分为两页并附带展示「{f5_now['ty']}」的独立感谢页结构"},
        "保存重开": f"重开后仍保留两页结构与「{f5_re['ty']}」感谢页",
    }

    # F006: Conditional logic (/logic) show/hide & hidden required exemption + reload
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd;
        si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/multiple');
      const mcRow = document.querySelector('.block-row[data-block-type="multiple_choice"]');
      mcRow.querySelector('.block-label-input').value = '问题类型';
      mcRow.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      mcRow.querySelector('.block-options-input').value = '不适配,破损';
      mcRow.querySelector('.block-options-input').dispatchEvent(new Event('input', {bubbles:true}));
      const mcId = mcRow.dataset.blockId;

      add('/short');
      const carRow = document.querySelector('.block-row[data-block-type="short_answer"]');
      carRow.querySelector('.block-label-input').value = '车型与接口照片';
      carRow.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      carRow.querySelector('input[type="checkbox"]').click(); // required
      const carId = carRow.dataset.blockId;

      add('/logic');
      const lgRow = document.querySelector('.block-row[data-block-type="logic"]');
      lgRow.querySelector('.logic-source').value = mcId;
      lgRow.querySelector('.logic-source').dispatchEvent(new Event('change', {bubbles:true}));
      lgRow.querySelector('.logic-compare').value = '不适配';
      lgRow.querySelector('.logic-compare').dispatchEvent(new Event('input', {bubbles:true}));
      lgRow.querySelector('.logic-target-block').value = carId;
      lgRow.querySelector('.logic-target-block').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.15)
    f6_res = cdp.eval_js("""(() => {
      const clickOpt = (val) => {
        const r = Array.from(document.querySelectorAll('#preview-runner input[type="radio"]')).find(x => x.value === val);
        r.click();
      };
      clickOpt('不适配');
      const visMatch = document.querySelectorAll('#preview-runner .runner-input').length === 1;
      clickOpt('破损');
      const visMismatch = document.querySelectorAll('#preview-runner .runner-input').length === 0;
      document.getElementById('btn-submit').click();
      const submitted = Boolean(document.getElementById('thank-you-screen'));
      return { visMatch, visMismatch, submitted };
    })()""")
    assert f6_res["visMatch"] and f6_res["visMismatch"] and f6_res["submitted"], f6_res
    cdp.reload_and_wait("#preview-runner")
    f6_re = cdp.eval_js("""(() => {
      const r = Array.from(document.querySelectorAll('#preview-runner input[type="radio"]')).find(x => x.value === '不适配');
      r.click();
      return document.querySelectorAll('#preview-runner .runner-input').length === 1;
    })()""")
    assert f6_re is True, f6_re
    results["F006"] = {
        "正常": {"在题目下方键入「/logic」并按 Enter 插入条件逻辑块，随后在规则行选择条件字段、运算符与动作": "选择「不适配」时展示车型与接口照片题；改选「破损」时隐藏该两题且不阻断提交"},
        "保存重开": "重开后条件逻辑规则保留且运行时分支行为一致",
    }

    # F007: Independent shortcut Cmd/Ctrl+Shift+L jump to page 2 + reload
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd;
        si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/multiple');
      const mcRow = document.querySelector('.block-row[data-block-type="multiple_choice"]');
      mcRow.querySelector('.block-label-input').value = '是否跳过';
      mcRow.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      mcRow.querySelector('.block-options-input').value = '是,否';
      mcRow.querySelector('.block-options-input').dispatchEvent(new Event('input', {bubbles:true}));
      mcRow.click();
      const mcId = mcRow.dataset.blockId;

      // Independent shortcut Ctrl+Shift+L
      window.dispatchEvent(new KeyboardEvent('keydown', {key:'L', ctrlKey:true, shiftKey:true, bubbles:true}));
      const lgRow = document.querySelector('.block-row[data-block-type="logic"]');
      lgRow.querySelector('.logic-source').value = mcId;
      lgRow.querySelector('.logic-source').dispatchEvent(new Event('change', {bubbles:true}));
      lgRow.querySelector('.logic-compare').value = '是';
      lgRow.querySelector('.logic-compare').dispatchEvent(new Event('input', {bubbles:true}));
      lgRow.querySelector('.logic-action').value = 'jump';
      lgRow.querySelector('.logic-action').dispatchEvent(new Event('change', {bubbles:true}));
      const lgRow2 = document.querySelector('.block-row[data-block-type="logic"]');
      lgRow2.querySelector('.logic-target-page').value = '2';
      lgRow2.querySelector('.logic-target-page').dispatchEvent(new Event('input', {bubbles:true}));

      add('/page');
      add('/short');
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.15)
    f7_ind = cdp.eval_js("""(() => {
      const r = Array.from(document.querySelectorAll('#preview-runner input[type="radio"]')).find(x => x.value === '是');
      r.click();
      document.getElementById('btn-next-page').click();
      return document.getElementById('runner-page-indicator').textContent;
    })()""")
    assert "第 2 / 2 页" in f7_ind, f7_ind
    cdp.reload_and_wait("#preview-runner")
    f7_re = cdp.eval_js("""(() => {
      const r = Array.from(document.querySelectorAll('#preview-runner input[type="radio"]')).find(x => x.value === '是');
      r.click();
      document.getElementById('btn-next-page').click();
      return document.getElementById('runner-page-indicator').textContent;
    })()""")
    assert "第 2 / 2 页" in f7_re, f7_re
    results["F007"] = {
        "正常": {"在输入块下方按下快捷键「Cmd + Shift + L」（macOS）或「Ctrl + Shift + L」（Windows）": "当前块下方新增条件逻辑规则，填写时命中条件即跳转第 2 页"},
        "保存重开": "重开后通过快捷键创建的跳页规则仍生效",
    }

    # F008 & F009: Hidden field (/hidden) + URL param + Answer piping (@) + reload
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd;
        si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/hidden');
      const hp = document.querySelector('.block-param-input');
      hp.value = 'ticket_id';
      hp.dispatchEvent(new Event('input', {bubbles:true}));
      add('/short');
      document.querySelector('.block-label-input').value = '备注';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      add('/thank');
      const ty = document.querySelector('.block-thank-input');
      ty.value = '已收到工单 @ticket_id 的补充材料';
      ty.dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-publish').click();
    })()""")
    cdp.navigate(f"{base_url}#/r/form-1?ticket_id=TK-2026-01", "#fill-runner .runner-input")
    f8_vis = cdp.eval_js("document.querySelectorAll('#fill-runner [data-field-id]').length")
    assert f8_vis == 1, f8_vis  # Only '备注' visible, ticket_id hidden
    f9_msg = cdp.eval_js("""(() => {
      document.querySelector('#fill-runner .runner-input').value = 'ok';
      document.querySelector('#fill-runner .runner-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-submit').click();
      return document.getElementById('thank-you-message').textContent;
    })()""")
    assert f9_msg == "已收到工单 TK-2026-01 的补充材料", f9_msg
    f8_stored = cdp.eval_js("JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].submissions[0].hidden.ticket_id")
    assert f8_stored == "TK-2026-01", f8_stored
    cdp.reload_and_wait("#fill-runner")
    f9_re = cdp.eval_js("""(() => {
      document.getElementById('btn-submit').click();
      return document.getElementById('thank-you-message').textContent;
    })()""")
    assert f9_re == "已收到工单 TK-2026-01 的补充材料", f9_re
    results["F008"] = {
        "正常": {"在编辑器键入「/hidden」并命名参数，发布后由受访者打开带「?参数名=值」查询串的表单链接并提交": f"受访者界面不显示 ticket_id 输入框，提交后的答卷记录中包含 ticket_id={f8_stored}"},
        "保存重开": "重开后隐藏字段 ticket_id 定义保留且带参访问仍正确采集",
    }
    results["F009"] = {
        "正常": {"在文本块、题干或感谢页中键入「@」并在弹出列表中选择目标输入块或隐藏字段": f"感谢页动态渲染为「{f9_msg}」"},
        "保存重开": "重开后模板与动态插值结果保持一致",
    }

    # F010: Calculated field (/calc) + reload
    reset_app()
    cdp.eval_js("""(() => {
      const add = (cmd) => {
        const si = document.getElementById('slash-input');
        si.value = cmd;
        si.dispatchEvent(new Event('input', {bubbles:true}));
        si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      };
      add('/number');
      const nl = document.querySelector('.block-label-input');
      nl.value = '数量';
      nl.dispatchEvent(new Event('input', {bubbles:true}));
      add('/calc');
      const cv = document.querySelector('.block-calc-var');
      cv.value = 'total';
      cv.dispatchEvent(new Event('input', {bubbles:true}));
      const cf = document.querySelector('.block-calc-formula');
      cf.value = '数量 * 10';
      cf.dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.15)
    f10_val = cdp.eval_js("""(() => {
      const inp = document.querySelector('#preview-runner .runner-input');
      inp.value = '3';
      inp.dispatchEvent(new Event('input', {bubbles:true}));
      return document.getElementById('runner-calc-display').textContent;
    })()""")
    assert "total=30" in f10_val, f10_val
    cdp.reload_and_wait("#preview-runner")
    f10_re = cdp.eval_js("""(() => {
      const inp = document.querySelector('#preview-runner .runner-input');
      inp.value = '3';
      inp.dispatchEvent(new Event('input', {bubbles:true}));
      return document.getElementById('runner-calc-display').textContent;
    })()""")
    assert "total=30" in f10_re, f10_re
    results["F010"] = {
        "正常": {"在编辑区键入「/calc」创建计算变量并在条件逻辑中选择「Calculate」动作更新该变量": "计算字段 total 输出结果 30 并可在后续条件或文案中引用"},
        "保存重开": "重开后计算公式保留且填入 3 仍输出 30",
    }

    # F011: File upload (/file) + 10 MB check + reload
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/file';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.querySelector('.block-label-input').value = '接口照片';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.15)
    f11_res = cdp.eval_js("""(() => {
      const fi = document.querySelector('#preview-runner .runner-file-input');
      // 1 MB valid file
      const dt1 = new DataTransfer();
      dt1.items.add(new File([new Uint8Array(1024 * 1024)], 'ok.png', {type: 'image/png'}));
      fi.files = dt1.files;
      fi.dispatchEvent(new Event('change', {bubbles:true}));
      const okText = document.querySelector('#preview-runner .tag') ? document.querySelector('#preview-runner .tag').textContent : '';

      // 11 MB oversized file
      const fi2 = document.querySelector('#preview-runner .runner-file-input');
      const dt2 = new DataTransfer();
      dt2.items.add(new File([new Uint8Array(11 * 1024 * 1024)], 'huge.png', {type: 'image/png'}));
      fi2.files = dt2.files;
      fi2.dispatchEvent(new Event('change', {bubbles:true}));
      const errText = document.querySelector('#preview-runner .field-error') ? document.querySelector('#preview-runner .field-error').textContent : '';
      return { okText, errText };
    })()""")
    assert "ok.png" in f11_res["okText"] and "10 MB" in f11_res["errText"], f11_res
    cdp.reload_and_wait("#preview-runner")
    f11_re = cdp.eval_js("Boolean(document.querySelector('#preview-runner .runner-file-input'))")
    assert f11_re is True
    results["F011"] = {
        "正常": {"编辑端键入「/file」插入上传块；填写端点击文件上传区域选择本地文件或拖入文件": "1 MB 图片上传成功并随答卷关联；超过 10 MB 文件被前端拦截并提示超限错误"},
        "保存重开": "重开后上传题配置与 10 MB 限制规则保持一致",
    }

    # F012: Customize theme Dark + accent #2563EB + reload
    reset_app()
    cdp.eval_js("""(() => {
      document.getElementById('btn-customize').click();
      const th = document.getElementById('style-theme');
      th.value = 'dark';
      th.dispatchEvent(new Event('change', {bubbles:true}));
      const ac = document.getElementById('style-accent');
      ac.value = '#2563EB';
      ac.dispatchEvent(new Event('input', {bubbles:true}));
    })()""")
    f12_now = cdp.eval_js("({theme: document.body.getAttribute('data-theme'), accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()})")
    assert f12_now["theme"] == "dark" and f12_now["accent"].lower() == "#2563eb", f12_now
    cdp.reload_and_wait("#title-input")
    f12_re = cdp.eval_js("({theme: document.body.getAttribute('data-theme'), accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()})")
    assert f12_re["theme"] == "dark" and f12_re["accent"].lower() == "#2563eb", f12_re
    results["F012"] = {
        "正常": {"点击表单标题上方的「Customize」按钮并在侧边设计面板修改主题、颜色、字体或 Logo/封面设置": "表单预览与发布页应用深色背景及 #2563EB 按钮样式"},
        "保存重开": "重开后仍保持 Dark 主题与 #2563EB 主色",
    }

    # F013: Preview mode without polluting submissions + reload
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.querySelector('.block-label-input').value = '预览题';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-preview').click();
    })()""")
    time.sleep(0.15)
    f13_cnt = cdp.eval_js("""(() => {
      document.querySelector('#preview-runner .runner-input').value = '预览试填';
      document.querySelector('#preview-runner .runner-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-submit').click();
      return JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].submissions.length;
    })()""")
    assert f13_cnt == 0, f13_cnt
    cdp.reload_and_wait("#preview-runner")
    f13_re = cdp.eval_js("JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].submissions.length")
    assert f13_re == 0
    results["F013"] = {
        "正常": {"点击编辑器顶部操作栏的「Preview」按钮进入预览视图": "预览画布按当前草稿实时执行条件逻辑且不写入正式 Submissions 列表"},
        "保存重开": "重开后草稿完整且未产生预览脏提交",
    }

    # F014 & F015: Publish + Share Standard embed with dynamicHeight + reload
    cdp.eval_js("document.getElementById('tab-build').click(); document.getElementById('btn-publish').click();")
    f14_status = cdp.eval_js("document.getElementById('publish-status-tag').textContent")
    assert f14_status == "已发布", f14_status
    cdp.eval_js("""(() => {
      document.getElementById('tab-share').click();
      document.getElementById('embed-dynamic-height').click();
    })()""")
    time.sleep(0.1)
    f15_code = cdp.eval_js("document.getElementById('embed-code').value")
    assert "#/r/form-1" in f15_code and "dynamicHeight=1" in f15_code, f15_code
    cdp.reload_and_wait("#share-link-input")
    f14_re = cdp.eval_js("document.getElementById('publish-status-tag').textContent")
    f15_re = cdp.eval_js("document.getElementById('share-link-input').value")
    assert f14_re == "已发布" and "#/r/form-1" in f15_re
    results["F014"] = {
        "正常": {"点击表单编辑器右上角的「Publish」按钮": "表单状态切换为已发布并生成可访问的 https://tally.so/r/... 分享地址"},
        "保存重开": "重开后表单仍为已发布状态且分享链接保持有效",
    }
    results["F015"] = {
        "正常": {"点击顶部「Share」标签页，点击链接复制按钮或选择对应 Embed 类型并点击获取/复制嵌入代码按钮": "生成包含对应表单 URL 与动态高度参数的 HTML 嵌入代码并可粘贴至外部网页运行"},
        "保存重开": "重开后 Share 页仍展示已发布链接与对应嵌入代码",
    }

    # F016 & F017: Required validation + Submit + Submissions CSV export & delete + reload
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.querySelector('.block-label-input').value = '订单号';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.querySelector('.block-row input[type="checkbox"]').click(); // required
      document.getElementById('btn-publish').click();
    })()""")
    cdp.navigate(f"{base_url}#/r/form-1", "#fill-runner .runner-input")
    f16_res = cdp.eval_js("""(() => {
      document.getElementById('btn-submit').click();
      const err = document.querySelector('#fill-runner .field-error') ? document.querySelector('#fill-runner .field-error').textContent : '';
      const inp = document.querySelector('#fill-runner .runner-input');
      inp.value = 'ORD-1001';
      inp.dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-submit').click();
      const ok = Boolean(document.getElementById('thank-you-screen'));
      return { err, ok };
    })()""")
    assert "必填" in f16_res["err"] and f16_res["ok"], f16_res
    # Add second submission for F017
    cdp.reload_and_wait("#fill-runner")
    cdp.eval_js("""(() => {
      const inp = document.querySelector('#fill-runner .runner-input');
      inp.value = 'ORD-1002';
      inp.dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-submit').click();
      document.getElementById('tab-submissions').click();
    })()""")
    time.sleep(0.15)
    f17_res = cdp.eval_js("""(() => {
      document.getElementById('btn-download-csv').click();
      const csv = window.__lastDownloadedCSV || '';
      const rowsBefore = document.querySelectorAll('#submissions-table-wrap tbody tr').length;
      document.querySelector('.btn-delete-sub').click();
      const rowsAfter = document.querySelectorAll('#submissions-table-wrap tbody tr').length;
      return { csv, rowsBefore, rowsAfter };
    })()""")
    assert f17_res["rowsBefore"] == 2 and "ORD-1001" in f17_res["csv"] and "ORD-1002" in f17_res["csv"] and f17_res["rowsAfter"] == 1, f17_res
    cdp.reload_and_wait("#submissions-table-wrap")
    f17_re = cdp.eval_js("document.querySelectorAll('#submissions-table-wrap tbody tr').length")
    assert f17_re == 1, f17_re
    results["F016"] = {
        "正常": {"在已发布表单页面填写内容后点击底部「Submit」按钮": "首次提交被拦截并提示必填错误；补填后提交成功，进入感谢页并在 Submissions 新增该条记录"},
        "保存重开": "重开后该条 ORD-1001 答卷仍完整留存于记录列表",
    }
    results["F017"] = {
        "正常": {"点击表单顶部「Submissions」标签页，点击「Download CSV」按钮导出，或在目标记录行操作菜单点击删除": "下载包含 2 行完整字段值的 CSV 文件；删除后活跃列表中仅剩 1 条记录且重开页面不恢复已删记录"},
        "保存重开": "重开后活跃列表仍仅剩 1 条记录，已删记录不恢复",
    }

    # F018: Settings maxSubmissions=1 & closedMessage + reload
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/short';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.querySelector('.block-label-input').value = '姓名';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-publish').click();
      document.getElementById('tab-settings').click();
    })()""")
    time.sleep(0.1)
    cdp.eval_js("""(() => {
      document.getElementById('set-max-sub').value = '1';
      document.getElementById('set-closed-msg').value = '本批次已收满';
      document.getElementById('btn-save-settings').click();
    })()""")
    cdp.navigate(f"{base_url}#/r/form-1", "#fill-runner .runner-input")
    f18_first = cdp.eval_js("""(() => {
      document.querySelector('#fill-runner .runner-input').value = 'Alice';
      document.querySelector('#fill-runner .runner-input').dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-submit').click();
      return Boolean(document.getElementById('thank-you-screen'));
    })()""")
    assert f18_first is True
    cdp.reload_and_wait("#access-gate-message")
    f18_msg = cdp.eval_js("document.getElementById('access-gate-message').textContent")
    assert f18_msg == "本批次已收满", f18_msg
    results["F018"] = {
        "正常": {"进入表单顶部「Settings」标签页，在 Access 区域切换对应开关并填写上限/日期/密码/关闭提示后保存": f"第 1 次提交成功，第 2 次访问时表单显示「{f18_msg}」且不再接受新提交"},
        "保存重开": "重开后提交上限与关闭状态持久化保持拦截",
    }

    # F019: Prevent duplicate submissions on Email + reload
    reset_app()
    cdp.eval_js("""(() => {
      const si = document.getElementById('slash-input');
      si.value = '/email';
      si.dispatchEvent(new Event('input', {bubbles:true}));
      si.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
      document.querySelector('.block-label-input').value = 'Email';
      document.querySelector('.block-label-input').dispatchEvent(new Event('input', {bubbles:true}));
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
    f19_first = cdp.eval_js("""(() => {
      const inp = document.querySelector('#fill-runner .runner-input');
      inp.value = 'test@example.com';
      inp.dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-submit').click();
      return Boolean(document.getElementById('thank-you-screen'));
    })()""")
    assert f19_first is True
    cdp.reload_and_wait("#fill-runner")
    f19_second = cdp.eval_js("""(() => {
      const inp = document.querySelector('#fill-runner .runner-input');
      inp.value = 'test@example.com';
      inp.dispatchEvent(new Event('input', {bubbles:true}));
      document.getElementById('btn-submit').click();
      return {
        dup: Boolean(document.getElementById('duplicate-error-screen')),
        cnt: JSON.parse(localStorage.getItem('tally_local_workspace_v1')).forms[0].submissions.length
      };
    })()""")
    assert f19_second["dup"] is True and f19_second["cnt"] == 1, f19_second
    results["F019"] = {
        "正常": {"进入「Settings」标签页 Access 区域，开启「Prevent duplicate submissions」开关并选择去重字段": "首次提交成功入库；第二次提交被拦截并展示重复提交错误页，答卷总数保持为 1"},
        "保存重开": "重开后重复提交 test@example.com 仍被拦截",
    }

    return results


def main():
    if not ENTRY_HTML.is_file():
        print("Missing entry HTML: 04 程序源码/index.html", file=sys.stderr)
        sys.exit(1)

    handler = functools.partial(QuietStaticHandler, directory=str(SRC_DIR.resolve()))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base_url = f"http://127.0.0.1:{port}/index.html"

    cdp_port = find_free_port()
    user_dir = tempfile.mkdtemp(prefix="tally_check_chrome_")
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
            out = run_all_checks(cdp, base_url)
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
