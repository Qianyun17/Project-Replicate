"""Derive project tasks and metrics without starting agents or touching Git."""
from graphlib import TopologicalSorter, CycleError
import re

TASKS = "00 项目管理/任务分配.md"
IMPROVE = "00 项目管理/改进清单.md"


def dependencies(rows):
    graph = {}
    for key, row in rows.items():
        value = row["依赖"].strip()
        deps = [] if value == "无" else re.split(r"[,，、\s]+", value)
        missing = set(deps) - rows.keys()
        if missing:
            raise ValueError(f"{key} 未知依赖 {sorted(missing)}")
        graph[key] = deps
        for field in ("负责人", "模板", "模板版本", "改进"):
            if not isinstance(row.get(field, ""), str):
                raise ValueError(f"{key} {field} 应为文本")
        count = row.get("人工次数")
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError(f"{key} 人工次数应为非负整数")
    try:
        list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise ValueError(f"循环依赖 {error.args[1]}") from error
    return graph


def reusable(row):
    return (row["方式"] in ("复用", "配置") and row["验收"] == "通过"
            and row["开发"] == "完成" and not row["人工"].strip()
            and all(row.get(k, "").strip() not in ("", "无", "待定", "待填写", "未验证")
                    for k in ("模板", "模板版本", "证据")))


def metric_line(rows, stats=None):
    if stats is not None:
        if "未统计" in stats:
            return f"模板化未统计 · 清单 {len(rows)} 项 · " + stats["未统计"]
        return stats["统计"] + " · " + stats["口径"] + " 生成时记录，当前以 status 为准。"
    return metrics(rows)


def metrics(rows, *, pending=(), declared=False):
    n = len(rows)
    if not n:
        return "模板化目标 ≥90% · 暂无功能，未统计"
    hits = sum(map(reusable, rows.values()))
    gap = max(0, (9*n+9)//10 - hits)
    counts = [r.get("人工次数") for r in rows.values()]
    human = "人工次数未记全" if None in counts else f"每十项人工 {10*sum(counts)/n:.1f} 次"
    if declared:
        human = "二卡登记 · " + human
        if pending:
            return f"按声明计入 {hits}/{n} · 待核 {'、'.join(sorted(pending))} · {human}"
        return f"按声明计入 {hits}/{n}（{100*hits/n:.2f}%） · 声明距 90% 差 {gap} 项 · {human}"
    if pending:
        return f"按记录模板化已确认 {hits}/{n} · 待核 {'、'.join(sorted(pending))} · {human}"
    return f"按记录模板化 {hits}/{n}（{100*hits/n:.2f}%） · 距 90% 差 {gap} 项 · {human}"


def stage(row, pending):
    if row["验收"] == "未通过":
        return "返工"
    if row["人工"].strip() or row["开发"] == "阻塞":
        return "待解除阻塞"
    if pending:
        return "等待 " + "、".join(pending)
    if row["验收"] == "通过":
        return "已验收"
    if row["开发"] == "完成":
        return "独立复验"
    return "开发中" if row["开发"] == "进行中" else "可分配"


def views(rows, stats=None):
    graph = dependencies(rows)
    states = {}
    for key in TopologicalSorter(graph).static_order():
        states[key] = stage(rows[key], [d for d in graph[key] if states[d] != "已验收"])
    tasks = ["# 任务分配", "", "主控统一集成。可分配不代表已派发。", ""]
    improve = ["# 改进清单", "", metric_line(rows, stats), "", "仅统计已验收并登记模板、版本和证据的复用与配置项。主控须复核记录。", ""]
    for key, row in sorted(rows.items()):
        title = key + " " + row["名称"]
        owner = row.get("负责人") or "主控"
        tasks.append(f'- {title} · {owner} · {states[key]} · 验法 {row["验法"]}')
        counted = reusable(row) if stats is None else key in stats.get("计入", ())
        count = row.get("人工次数")
        if counted and not count and not row.get("改进"):
            continue
        template = row["方式"] in ("配置", "复用")
        reason = row.get("改进")
        if template and stats is not None and ("未统计" in stats or key in stats["待核"]):
            why = stats.get("待核原因", {}).get(key, "先核验收依据、模板版本及人工记录")
            reason = "待核 · " + why + (" · " + reason if reason else "")
        elif not reason:
            reason = "核对模块与实测记录" if template else "评估可复用部分"
            if template and stats is not None and count:
                reason = "复盘人工介入"
        human = "未记录" if count is None else count
        improve.append(f'- {title} · 人工 {human} · {reason}')
    return {TASKS: "\n".join(tasks)+"\n", IMPROVE: "\n".join(improve)+"\n"}


def trend(previous, current):
    if not previous or not current:
        return "暂无可比基线"
    shared = sorted(previous.keys() & current.keys())
    if not shared:
        return "两版无共同功能"
    deltas = {}
    for key in shared:
        before, after = previous[key].get("人工次数"), current[key].get("人工次数")
        if before is None or after is None:
            return "人工次数未记全，不能比较"
        if after < before:
            raise ValueError(f"{key} 累计次数回退，请核对依据")
        deltas[key] = after - before
    ranking = sorted(deltas, key=deltas.get, reverse=True)
    detail = "、".join(f"{k} +{deltas[k]}" for k in ranking if deltas[k]) or "无新增"
    return f"共同功能 {len(shared)} 项 · 本轮每十项新增人工 {10*sum(deltas.values())/len(shared):.1f} 次 · {detail}"
