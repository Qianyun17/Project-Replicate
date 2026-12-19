"""Read a deliberately supplied Grok session locally. Never print tool inputs or model output."""

import json
from pathlib import Path
import re
import verified

EXT = (
    r"\.(?:[cm]?[jt]sx?|html?|css|py|rb|php|swift|kt|rs|go|java|cpp|cs|vue|svelte|dart)"
)
WRITE = re.compile(
    r"""(?:>+|\btee\s+(?:-a\s+)?|\b(?:cp|mv)\s+\S+\s+)\s*["']?([^"'\n;<>&|]+?"""
    + EXT
    + r""")(?=["'\s;]|$)""",
    re.I,
)


def writes(call):
    if "function" in call:
        tool = call["function"]
        if tool.get("name") not in (
            "write",
            "search_replace",
            "edit",
            "write_file",
            "multi_edit",
        ):
            return []
        a = tool["arguments"]
        a = json.loads(a) if isinstance(a, str) else a
        path = a.get("file_path") or a.get("path") or ""
        return [path] if re.search(EXT + "$", path, re.I) else []
    for name in ("writeToolCall", "editToolCall", "searchReplaceToolCall"):
        if name in call:
            args = call[name]["args"]
            path = args.get("path") or args.get("file_path", "")
            return [path] if re.search(EXT + "$", path, re.I) else []
    cmd = call.get("shellToolCall", {}).get("args", {}).get("command", "")
    # Shell redirections inside a quoted source literal are not separate shell calls.
    import ast

    paths = []
    term = None
    body = []
    for line in cmd.splitlines():
        if term is not None:
            if line.strip() == term:
                try:
                    tree = ast.parse("\n".join(body))
                except (ValueError, SyntaxError, RecursionError):
                    tree = None
                if tree:
                    for node in ast.walk(tree):
                        if (
                            not isinstance(node, ast.Call)
                            or not isinstance(node.func, ast.Attribute)
                            or node.func.attr not in ("write_text", "write_bytes")
                        ):
                            continue
                        src = node.func.value
                        if (
                            isinstance(src, ast.Call)
                            and getattr(src.func, "id", "") == "Path"
                            and src.args
                            and isinstance(src.args[0], ast.Constant)
                        ):
                            x = src.args[0].value
                            if isinstance(x, str) and re.search(EXT + "$", x, re.I):
                                paths.append(x)
                term = None
                body = []
            else:
                body.append(line)
            continue
        paths.extend(WRITE.findall(line))
        match = re.search(r"""<<-?\s*["']?(\w+)["']?\s*$""", line)
        if match:
            term = match.group(1)
    return paths


def prototype(name, root):
    return (root / name).resolve().is_relative_to((root / "02 技术设计").resolve())


def audit(events, root, url, started, folder=Path(".")):
    sid = None
    inputs = 0
    finished = matched = False
    hits = []
    opened = {}
    seen = set()
    for event in events:
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            if sid or not event.get("session_id") or not event.get("cwd"):
                raise ValueError("缺完整原生会话")
            sid = event["session_id"]
            if Path(event["cwd"]).resolve() != root.resolve():
                raise ValueError("目录不一致")
        if kind not in {"user", "tool_call", "result"}:
            continue
        if finished or not sid or event.get("session_id") != sid:
            raise ValueError("会话不一致")
        if kind == "user":
            inputs += 1
            texts = [
                s.get("text")
                for s in event["message"]["content"]
                if s.get("type") == "text"
            ]
            if texts not in ([url], ["复刻 " + url]):
                raise ValueError("非独立目标输入")
        if kind == "result":
            if event.get("subtype") != "success" or event.get("is_error"):
                raise ValueError("会话未正常结束")
            finished = True
        if kind != "tool_call":
            continue
        call = event["tool_call"]
        when = int(event["timestamp_ms"])
        key = event["call_id"]
        if when <= 0 or not key or inputs != 1:
            raise ValueError("缺原生时间或请求")
        if event["subtype"] == "started":
            if key in seen:
                raise ValueError("重复调用")
            seen.add(key)
            opened[key] = (when, call)
        elif event["subtype"] == "completed":
            then, initial = opened.pop(key)
            if when < then:
                raise ValueError("调用时序错误")
            if then > started:
                continue
            tool = next(
                (name for name, entry in initial.items() if isinstance(entry, dict)),
                None,
            )
            result = call[tool].get("result", {})
            ok = "success" in result and result["success"] is not False
            cmd = initial.get("shellToolCall", {}).get("args", {}).get("command", "")
            if ok and then <= started <= when and re.search(r"\brae\.py\s+run\s", cmd):
                matched = True
            for name in writes(initial):
                path = (root / name).resolve()
                if not prototype(path, root / folder):
                    hits.append(
                        {
                            "时间毫秒": then,
                            "位置": "工作区内"
                            if path.is_relative_to(root)
                            else "工作区外",
                            "类型": path.suffix,
                            "工具回执": "调用成功，复核内容"
                            if ok
                            else "失败或未知，检查是否部分写入",
                        }
                    )
    if not (sid and finished and inputs == 1 and matched and not opened):
        raise ValueError("缺同一会话的输入、技术验证运行或结束记录")
    return {
        "顺序": "发现提前写入线索，须复核"
        if hits
        else "已识别的调用未发现提前写入，仍须独立复核",
        "探针首次通过毫秒": started,
        "需复核": hits,
    }


def report(folder, f, events):
    records, _ = verified.judge(f)
    if len(records) < 4:
        raise ValueError("未取得有效技术验证")
    when = next(x["时间"] for x in verified.read(f, verified.history(4)) if x["通过"])
    if not events.is_file() or events.is_symlink():
        raise ValueError("须提供明确的本地会话记录")
    with events.open(encoding="utf8") as stream:
        return audit(
            (json.loads(line) for line in stream if line.strip()),
            Path.cwd(),
            verified.target(f)["链接"],
            int(when) // 1000000,
            folder,
        )
