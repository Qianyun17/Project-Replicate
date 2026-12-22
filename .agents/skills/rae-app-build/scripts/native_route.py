"""Route work through the controller's trusted Codex app-server transport."""
import hashlib
import json
from pathlib import Path

import model_route as policy

READ_ONLY = "read-only"
WORKSPACE_WRITE = "workspace-write"
STANDARD_TIER = "default"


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


def sandbox_policy(mode):
    if mode == READ_ONLY:
        return dict(type="readOnly", networkAccess=False)
    if mode == WORKSPACE_WRITE:
        return dict(type="workspaceWrite", writableRoots=[], networkAccess=False,
                    excludeTmpdirEnvVar=True, excludeSlashTmp=True)
    raise ValueError("未知的宿主执行范围")


def start(call, cwd, model=policy.CONTROLLER, effort=policy.EFFORT, *, mode=READ_ONLY, authorize=None, receipt=None):
    root = str(Path(cwd).resolve(strict=True))
    sandbox = sandbox_policy(mode)
    config = {"model_reasoning_effort": effort}
    if mode == WORKSPACE_WRITE:
        if authorize is None or authorize() is not True:
            raise ValueError("未确认本单的独占项目写入授权")
        config["sandbox_workspace_write"] = dict(
            writable_roots=[], network_access=False, exclude_tmpdir_env_var=True, exclude_slash_tmp=True)
    result = call("thread/start", cwd=root, model=model, config=config, sandbox=mode,
                  runtimeWorkspaceRoots=[root], approvalPolicy="never", serviceTier=STANDARD_TIER)
    actual = result.get("sandbox", {})
    if (actual.get("type") != sandbox["type"] or actual.get("networkAccess", False) is not False
            or result.get("approvalPolicy") != "never"):
        raise ValueError("原生沙箱或权限策略与本单执行范围不符")
    if mode == WORKSPACE_WRITE and (
            result.get("runtimeWorkspaceRoots") != [root] or actual.get("writableRoots") != []
            or actual.get("excludeTmpdirEnvVar") is not True or actual.get("excludeSlashTmp") is not True):
        raise ValueError("原生沙箱无法证明仅向本单独占项目根写入")
    if result.get("serviceTier") != STANDARD_TIER:
        raise ValueError("原生宿主未确认 Standard 速度")
    thread_id = verify(result["thread"], cwd, model, effort)
    read(call, thread_id, cwd, model, effort)
    if receipt is not None:
        receipt.update(sandbox={key: actual.get(key, expected) for key, expected in sandbox.items()},
                       runtimeWorkspaceRoots=result.get("runtimeWorkspaceRoots"),
                       approvalPolicy=result["approvalPolicy"], serviceTier=result["serviceTier"])
    return thread_id


def check_quota(call):
    policy.require_included_usage(call("account/rateLimits/read"))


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
    usage = call("account/rateLimits/read")
    policy.require_included_usage(usage)
    return json.dumps({"models": "\n".join(lines), "usage": usage, "speed": "standard"})


def prepare(call, cwd, owner, task, level, state, *, previous=None, mode=READ_ONLY, authorize=None):
    """Choose settings for one host-authorized assignment."""
    parent = read(call, owner, cwd)
    scope = dict(owner=owner, cwd=str(Path(cwd).resolve(strict=True)), mode=mode, task=task,
                 level=level, state=state)
    sandbox_policy(mode)
    if state == "retry-reviewed":
        if (not previous or previous.get("owner") != owner or previous.get("status") != "failed"
                or previous.get("retryAllowed") is not True
                or any(previous.get(key) != scope[key] for key in ("cwd", "mode"))):
            raise ValueError("须由原中控核实同一范围内可重派的明确失败回件")
    elif previous is not None:
        raise ValueError("有原件须先复核")
    report = policy.plan(task, level, parent["model"], state, lambda: inventory(call),
                         parent["reasoningEffort"])
    if "原生参数" not in report:
        raise ValueError(report["操作"])
    settings = report["原生参数"]
    model, effort = settings["model"], settings["reasoning_effort"]
    route = dict(scope, model=model, effort=effort)
    readback = {}
    child = start(call, cwd, model, effort, mode=mode, receipt=readback,
                  authorize=None if authorize is None else lambda: authorize(dict(route)))
    if child == owner or (previous and child == previous["child"]):
        raise ValueError("须使用独立新委托")
    return dict(route, child=child, status="prepared", selection=report, sandboxReadback=readback)


def send(call, cwd, assignment, prompt, *, reserve, authorize=None):
    """Reserve one send after the current authority, quota and origin are rechecked."""
    a = assignment
    if a["status"] != "prepared" or str(Path(cwd).resolve(strict=True)) != a["cwd"]:
        raise ValueError("未确认本次唯一派发")
    mode = a["mode"]
    sandbox = sandbox_policy(mode)
    read(call, a["owner"], cwd)
    read(call, a["child"], cwd, a["model"], a["effort"])
    check_quota(call)
    a["promptSha256"] = hashlib.sha256(prompt.encode("utf8")).hexdigest()
    if mode == WORKSPACE_WRITE and (authorize is None or authorize(dict(a)) is not True):
        raise ValueError("发送前未能复核本单的独占项目写入授权")
    if reserve(dict(a, status="pending")) is not True:
        raise ValueError("未确认本次唯一派发")
    a["status"] = "unknown"
    turn = call("turn/start", threadId=a["child"], model=a["model"], effort=a["effort"],
                cwd=a["cwd"], runtimeWorkspaceRoots=[a["cwd"]], sandboxPolicy=sandbox,
                approvalPolicy="never", serviceTierForTurn=STANDARD_TIER,
                input=[{"type": "text", "text": prompt}])["turn"]
    if not isinstance(turn.get("id"), str) or not turn["id"].strip():
        raise ValueError("派发未取得回合编号，查原件，勿重发")
    a.update(turn=turn["id"], status="active")


def native_failure(turn):
    """Classify a matched failed terminal without relaying private provider text."""
    error = turn.get("error")
    code = error.get("codexErrorInfo") if isinstance(error, dict) else None
    if code not in ("serverOverloaded", "internalServerError", "inferenceHookDenied",
                    "usageLimitExceeded", "unauthorized", "sandboxError", "badRequest"):
        code = "unknown"
    return code, code in ("serverOverloaded", "internalServerError")


def collect(call, cwd, assignment, event, *, accepted):
    """Hand a terminal result back to the same owner. Business acceptance stays separate."""
    a = assignment
    turn = event.get("turn", {})
    if (a["status"] != "active" or event.get("threadId") != a["child"]
            or turn.get("id") != a["turn"] or turn.get("status") not in ("completed", "failed")):
        raise ValueError("回件不明，核原委托，不重派")
    if turn["status"] == "completed" and (turn.get("error") or type(accepted) is not bool):
        raise ValueError("回合完成但验收状态不明确，查原件，勿重发")
    child = read(call, a["child"], cwd, a["model"], a["effort"])
    read(call, a["owner"], cwd)
    a["configuredReadback"] = dict(model=child["model"], effort=child["reasoningEffort"])
    a["status"] = "returned" if turn["status"] == "completed" and accepted else "failed"
    if turn["status"] == "failed":
        a["nativeFailure"], a["retryAllowed"] = native_failure(turn)
        a["failureKind"] = "service" if a["retryAllowed"] else "native"
    elif accepted is False:
        a.update(failureKind="business", retryAllowed=True)
    else:
        a["retryAllowed"] = False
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


def run(call, cwd, owner, *, decide, reserve, receive, record, mode=READ_ONLY, authorize=None):
    """Retry a confirmed business or service failure once per kind after owner review.

    Host callbacks own current authority, event filtering and the durable order ledger.
    """
    sandbox_policy(mode)
    if mode == WORKSPACE_WRITE and authorize is None:
        raise ValueError("未确认本单的独占项目写入授权")
    account = call("account/read", refreshToken=False).get("account") or {}
    if account.get("type") != "chatgpt":
        raise ValueError("未确认原生订阅登录，未开始新回合")
    previous = None
    retried = set()
    while True:
        read(call, owner, cwd)
        order = decide(owner, previous and dict(previous))
        if order is None:
            return previous
        task, level, prompt = order
        state = "retry-reviewed" if previous else "ready"
        if previous:
            retried.add(previous["failureKind"])
        assignment = prepare(call, cwd, owner, task, level, state, previous=previous,
                             mode=mode, authorize=authorize)
        send(call, cwd, assignment, prompt, reserve=reserve, authorize=authorize)
        event, accepted = receive(dict(assignment))
        result = collect(call, cwd, assignment, event, accepted=accepted)
        if result.get("failureKind") in retried:
            result["retryAllowed"] = False
        if record(owner, dict(result), event) is not True:
            raise ValueError("原中控未确认收件，查原账")
        if not result["retryAllowed"]:
            return result
        previous = result
