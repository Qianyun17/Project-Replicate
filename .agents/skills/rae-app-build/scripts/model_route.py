"""Select a Codex worker from the controller's current native model listing."""

import json
import math
import re
import time

CONTROLLER = "gpt-6.3-astra"
EFFORT = "medium"
TASKS = {
    "controller": "总中控、项目中控或承担分派的子中控",
    "light": "提取、整理、格式转换等低风险小任务",
    "code": "实现、调试及复测",
    "interface": "界面对照、视觉判断及真实界面操作",
    "architecture": "架构、复杂接口及高影响设计",
    "review": "独立审阅或验收",
}
LEVELS = {
    "simple": "边界清楚、结果易验",
    "routine": "多步或跨文件，依赖与验证路径清楚",
    "complex": "高影响、边界不明或需跨层验证",
}
REPORTS = {
    "unknown": "先核本单授权、唯一写者、原委托和停撤。",
    "active": "沿原委托查回，不另派。",
    "stopped": "保留停撤及原件。",
    "failed": "执行者把原委托、实际结果、剩余和备选交原中控；主控核失败、原委托和影响后裁决。",
}
READY = ("ready", "retry-reviewed")

ASTRA = (CONTROLLER, "gpt-6.2-astra")
SOL = ("gpt-6.2-sol", "gpt-6.1-sol")
LUNA = ("gpt-6-luna", "gpt-5.6-luna")
TERRA = ("gpt-6.1-terra",)

# OpenAI Standard rate card for ChatGPT Plus, Pro, and Business.
RATE_CARD = "https://help.openai.com/en/articles/12642688-chatgpt-rate-card-for-plus-pro-and-business"
STANDARD = {
    "gpt-6.3-astra": (200, 10, 1000),
    "gpt-6.2-astra": (200, 10, 1000),
    "gpt-6.2-sol": (50, 2.5, 250),
    "gpt-6.1-sol": (50, 2.5, 250),
    "gpt-6.1-terra": (25, 1.25, 125),
    "gpt-6-luna": (2.5, 0.25, 12.5),
    "gpt-5.6-luna": (5, 0.5, 30),
}
SUBSCRIPTION_SOURCE = "https://learn.chatgpt.com/docs/pricing"
ASTRA_USAGE_SOURCE = "https://community.openai.com/t/what-does-permanent-3x-usage-actually-mean-in-codex/1434789/3"
ASTRA_USAGE_PLANS = ("plus", "pro", "promax", "business")
TOKEN_FIELDS = ("uncached_input", "cached_input", "output")

NATIVE_ROW = re.compile(r"^- `(gpt-[\w.-]+)`: .*\bReasoning efforts: ([^.]+)\.$")


def hint(command):
    return ("仅给定材料的只读命令行任务由外层用 dispatch。桌面首次或经复核再派前，主控读取本轮 list_agent_models 和 get_usage_limits，"
            "将模型清单与额度用 JSON 从标准输入送给 "
            + command + "route code routine --controller-model gpt-6.3-astra --controller-effort medium --dispatch-state ready"
            "（常规编码示例）。核原生型号、用量和权限后发送并回读。用法见《全流程执行》。")


def available_models(source):
    roster = {}
    for line in source.splitlines():
        match = NATIVE_ROW.fullmatch(line.strip())
        if match is None:
            continue
        model, efforts = match.groups()
        if model in roster:
            raise ValueError("原生清单存在重复模型，重新获取本轮结果。")
        roster[model] = {entry.strip().removesuffix(" (default)") for entry in efforts.split(",")}
    return roster


def preferences(task, level):
    if task == "controller":
        return (CONTROLLER,), EFFORT
    if task == "architecture" or (level == "complex" and task != "interface"):
        return ASTRA, "high"
    if task == "interface":
        return TERRA + SOL + ASTRA, "low" if level == "simple" else "medium"
    if task == "light":
        return LUNA + SOL + ASTRA, "low" if level == "simple" else "medium"
    if level == "simple":
        return SOL[::-1] + ASTRA, "low"
    return SOL + ASTRA, "medium"


def inputs(source):
    if not source.lstrip().startswith("{"):
        return source, {}, None, None
    try:
        payload = json.loads(source)
    except ValueError:
        raise ValueError("分派 JSON 无法读取，重新传入本轮模型和额度数据。") from None
    models = payload.get("models")
    usage = payload.get("usage")
    if not isinstance(models, str) or (usage is not None and not isinstance(usage, dict)):
        raise ValueError("分派 JSON 需要 models 原生清单与 usage 原生额度对象。")
    speed = payload.get("speed")
    if speed not in (None, "standard", "fast", "ultrafast"):
        raise ValueError("速度须来自受托宿主，未核实则留空。")
    tokens = payload.get("tokens")
    if tokens is None:
        return models, usage or {}, None, speed
    if (not isinstance(tokens, dict) or set(tokens) != set(TOKEN_FIELDS) or
            any(type(tokens[k]) is not int or not 0 <= tokens[k] <= 10**12 for k in TOKEN_FIELDS)):
        raise ValueError("tokens 须提供三项非负整数：未缓存输入、缓存输入、输出。")
    return models, usage or {}, tuple(tokens[k] for k in TOKEN_FIELDS), speed


def usage_bucket(usage):
    by_id = usage.get("rateLimitsByLimitId")
    bucket = by_id.get("codex") if isinstance(by_id, dict) else None
    if bucket is None:
        bucket = usage.get("rateLimits")
    if not isinstance(bucket, dict) or bucket.get("limitId") not in (None, "codex"):
        bucket = {}
    return bucket


def require_included_usage(usage):
    quota = allowance(usage, time.time())
    credits_data = usage_bucket(usage).get("credits")
    if (quota["状态"] not in ("可用", "紧张") or not isinstance(credits_data, dict)
            or credits_data.get("hasCredits") is not False or credits_data.get("unlimited") is not False):
        raise ValueError("额度不可用，或无法确认仅消耗订阅内额度，未开始新回合")


def allowance(usage, now):
    bucket = usage_bucket(usage)
    blocked = any(source.get("ordinaryUsageAllowed") is False
                  or source.get("spendControlReached") is True
                  or source.get("rateLimitReachedType")
                  for source in (usage, bucket))
    windows = {}
    fresh = True
    tight = False
    for key in ("primary", "secondary"):
        window = bucket.get(key)
        if window is None:
            continue
        window = window if isinstance(window, dict) else {}
        used = window.get("usedPercent")
        valid_percent = type(used) is int or (type(used) is float and math.isfinite(used))
        remaining = max(0, min(100, 100 - used)) if valid_percent else None
        reset = window.get("resetsAt")
        reset = reset if type(reset) is int and reset > 0 else None
        windows[key] = {"剩余百分比": remaining, "重置时间Unix秒": reset}
        blocked |= remaining == 0
        fresh &= remaining is not None and reset is not None and reset > now
        duration = window.get("windowDurationMins")
        if (remaining is not None and 0 < remaining <= 25 and reset is not None and
                type(duration) is int and duration > 0 and now < reset):
            tight |= remaining < 100 * min(1, (reset - now) / (duration * 60))
    if blocked:
        status = "受限"
    elif not windows or not fresh:
        status = "未知"
    else:
        status = "紧张" if tight else "可用"
    plan_type = bucket.get("planType")
    return {"状态": status, "套餐": plan_type if plan_type in
            ("plus", "pro", "promax", "business", "enterprise", "edu", "free") else "未知", **windows}


def credits(rates, tokens):
    return sum(rate * count for rate, count in zip(rates, tokens)) / 1_000_000


def plan(task, level, controller, state, read_models, controller_effort=None):
    if task not in TASKS or level not in LEVELS:
        raise ValueError("任务类型或难度无效，原中控须重核。难度仅 simple、routine、complex")
    if state not in (*READY, *REPORTS):
        raise ValueError("派发状态无效")
    result = {
        "任务类型": TASKS[task],
        "难度依据": LEVELS[level],
        "主控要求": CONTROLLER, "主控强度": EFFORT,
    }
    if state in REPORTS:
        return {**result, "状态": "待中控核实", "操作": REPORTS[state]}
    if (controller, controller_effort) != (CONTROLLER, EFFORT):
        return {**result, "状态": "待中控核实",
                "操作": "由原生界面核实中控模型及 medium 推理。当前会话若不符，由获准的 Astra 主控接手。"}
    source, usage, tokens, speed = inputs(read_models())
    quota = allowance(usage, time.time())
    result["额度"] = quota
    if quota["状态"] == "受限":
        return {**result, "状态": "待中控核实",
                "操作": "普通额度受限，暂停派发并等自然恢复或核实现有权限。继续独立且获准的事项。"}
    if quota["状态"] == "未知":
        return {**result, "状态": "待中控核实",
                "操作": "重新读取当前宿主 get_usage_limits。先缩小上下文、减少并行，继续独立且获准的事项。"}
    roster = available_models(source)
    models, effort = preferences(task, level)
    candidates = [model for model in models if effort in roster.get(model, ())]
    if not candidates:
        return {**result, "状态": "待中控核实",
                "操作": "本轮清单缺适合的模型及推理组合。重新核原生能力或调整任务拆分。"}
    model = candidates[0]
    astra_usage = speed == "standard" and quota["套餐"] in ASTRA_USAGE_PLANS
    reason = "按任务能力、难度和原生可用档位排序"
    if astra_usage and model in ASTRA and all(candidate in candidates for candidate in ASTRA):
        # The two capable Astra generations have equal Standard credit rates.
        model = CONTROLLER
        reason = "同套餐标准速度下，优先采用订阅内可用量约为 6.2 Astra 三倍的 6.3 Astra"
    elif model in SOL and any(candidate in candidates for candidate in ASTRA):
        reason = "当前难度由 Sol 胜任，标准 Credits 费率低于同场可用的 Astra"
    subscription = {
        "速度": speed or "未知",
        "选型依据": reason,
        "Astra订阅口径已匹配": astra_usage,
        "Astra订阅口径来源": ASTRA_USAGE_SOURCE,
        "较低标准费率参考": "6.1 Sol 与 6.2 Sol 标准费率相同，低于 Astra",
        "6.1 Sol订阅口径": "无长上下文附加费" if quota["套餐"] in ASTRA_USAGE_PLANS else "当前套餐未核适用",
        "Sol订阅口径来源": SUBSCRIPTION_SOURCE,
    }
    cost = {
        "标准速度Credits每百万": dict(zip(TOKEN_FIELDS, STANDARD[model])),
        "标准速度任务预估Credits": None if tokens is None else credits(STANDARD[model], tokens),
        "来源": RATE_CARD,
    }
    action = ("原中控用当前获准的原生通道送达，回读实际模型和推理强度。"
              "失败交原中控复核；送达未明先查原件。")
    if quota["状态"] == "紧张":
        action = "余量相对距重置时间偏紧，缩小上下文、减少并行和重复尝试，保留足够的推理级别。" + action
    return {**result, "状态": "有执行建议",
            "原生参数": {"model": model, "reasoning_effort": effort},
            "订阅参考": subscription, "费用参考": cost, "操作": action}
