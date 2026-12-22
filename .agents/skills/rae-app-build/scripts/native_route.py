"""Trusted Codex app-server host only. No task text, grants or RPC from project files."""
import json
from pathlib import Path

import model_route as policy


def verify(thread, cwd, model=policy.CONTROLLER, effort=policy.EFFORT):
    if (thread.get("model"), thread.get("reasoningEffort")) != (model, effort):
        raise ValueError("会话型号或推理档位不符，退回原中控核对")
    if not thread.get("id") or Path(thread["cwd"]).resolve(strict=True) != Path(cwd).resolve(strict=True):
        raise ValueError("委托位置或会话不符")
    return thread["id"]


def read(call, thread_id, cwd, *settings):
    thread = call("thread/read", threadId=thread_id)["thread"]
    if verify(thread, cwd, *settings) != thread_id:
        raise ValueError("回读会话不符")
    return thread


def start(call, cwd, model=policy.CONTROLLER, effort=policy.EFFORT):
    # Start without task contents. Leave sandbox and permissions to the trusted host.
    result = call("thread/start", cwd=str(cwd), model=model,
                  config={"model_reasoning_effort": effort})
    thread_id = verify(result["thread"], cwd, model, effort)
    read(call, thread_id, cwd, model, effort)
    return thread_id


def inventory(call):
    lines = []
    cursor = None
    seen = set()
    while True:
        page = call("model/list", cursor=cursor, limit=100)
        for row in page["data"]:
            if not row.get("hidden"):
                efforts = ", ".join(x["reasoningEffort"] for x in row["supportedReasoningEfforts"])
                lines.append(f"- `{row['model']}`: Codex. Reasoning efforts: {efforts}.")
        cursor = page.get("nextCursor")
        if not cursor:
            break
        if cursor in seen:
            raise ValueError("模型清单分页重复")
        seen.add(cursor)
    return json.dumps({"models": "\n".join(lines), "usage": call("account/rateLimits/read")})


def prepare(call, cwd, owner, task, level, state, *, previous=None):
    """Choose settings for one host-authorized assignment. Never retry on ambiguous delivery."""
    parent = read(call, owner, cwd)
    if state == "retry-reviewed":
        if not previous or previous["owner"] != owner or previous["status"] != "failed":
            raise ValueError("须由原中控核实已结束的失败回件")
    elif previous is not None:
        raise ValueError("有原件须先复核")
    report = policy.plan(task, level, parent["model"], state, lambda: inventory(call),
                         parent["reasoningEffort"])
    if "原生参数" not in report:
        raise ValueError(report["操作"])
    settings = report["原生参数"]
    model, effort = settings["model"], settings["reasoning_effort"]
    child = start(call, cwd, model, effort)
    if child == owner or (previous and child == previous["child"]):
        raise ValueError("须使用独立新委托")
    return dict(owner=owner, child=child, model=model, effort=effort, status="prepared")


def send(call, cwd, assignment, prompt, *, reserve):
    """reserve must atomically check current authority and record a unique pending send."""
    a = assignment
    read(call, a["owner"], cwd)
    read(call, a["child"], cwd, a["model"], a["effort"])
    if a["status"] != "prepared" or reserve(dict(a)) is not True:
        raise ValueError("未确认本次唯一派发")
    a["status"] = "unknown"
    turn = call("turn/start", threadId=a["child"], model=a["model"], effort=a["effort"],
                input=[{"type": "text", "text": prompt}])["turn"]
    a.update(turn=turn["id"], status="active")


def collect(call, cwd, assignment, event, *, accepted):
    """Hand a terminal result back to the same owner. Business acceptance stays separate."""
    a = assignment
    turn = event["turn"]
    if (a["status"] != "active" or event["threadId"] != a["child"]
            or turn["id"] != a["turn"] or turn["status"] not in ("completed", "failed")):
        raise ValueError("回件不明，核原委托，不重派")
    read(call, a["child"], cwd, a["model"], a["effort"])
    read(call, a["owner"], cwd)
    ok = turn["status"] == "completed" and not turn.get("error") and accepted is True
    a["status"] = "returned" if ok else "failed"
    return dict(a)


def resume(call, cwd, owner):
    """Resume only the host-confirmed controller in this exact workspace."""
    read(call, owner, cwd)
    result = call("thread/resume", threadId=owner, cwd=str(cwd), model=policy.CONTROLLER,
                  config={"model_reasoning_effort": policy.EFFORT}, excludeTurns=True)
    if verify(result["thread"], cwd) != owner:
        raise ValueError("未恢复原中控")
    read(call, owner, cwd)
    return owner


def run(call, cwd, owner, *, decide, reserve, receive, record):
    """Host callbacks own the grant, event stream and durable original-order ledger.

    Only the original controller decides a new scope after a confirmed failure.
    Stop on any ambiguous event or missing receipt; never replay an uncertain turn.
    """
    previous = None
    while True:
        read(call, owner, cwd)
        order = decide(owner, previous and dict(previous))
        if order is None:
            return previous
        task, level, prompt = order
        state = "retry-reviewed" if previous else "ready"
        assignment = prepare(call, cwd, owner, task, level, state, previous=previous)
        send(call, cwd, assignment, prompt, reserve=reserve)
        event, accepted = receive(dict(assignment))
        result = collect(call, cwd, assignment, event, accepted=accepted)
        if record(owner, dict(result), event) is not True:
            raise ValueError("原中控未确认收件，查原账")
        if result["status"] != "failed":
            return result
        previous = result
