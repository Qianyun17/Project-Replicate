"""Deterministic evidence checks. No subprocesses, network, filesystem or model calls."""

import project_layout
import json
from contextlib import contextmanager
from contextvars import ContextVar
from html.parser import HTMLParser
import re
import unicodedata
from pathlib import PurePosixPath
from project import unique, DATA, HAND
import stage as s
import specification as spec
from independent import implementation_paths, independent_lock, independent_progress, sha

BASE = "00 项目管理/执行/"
TARGET = BASE + "目标.json"
CASES = ("正常", "异常恢复", "保存重开")
SCRIPTS = {
    4: "02 技术设计/probe.py",
    5: "05 测试与验收/check.py",
    6: "05 测试与验收/independent.py",
    7: "05 测试与验收/smoke.py",
}
STEPS = [
    "核实目标与原版入口",
    "全量拆解与独立查漏",
    "方案审核与验证计划",
    "隔离实测关键风险",
    "实现并逐项对照",
    "独立环境复验",
    "交付与重开",
]
MANUAL = "06 部署与运行/使用说明.md"
VERSION = "07 成品与交付/版本记录.md"
DOCS = ["README.md", HAND, MANUAL, VERSION, s.REPORT]
FIELDS = {
    1: "版本 用户 任务 交付物 不可接受错误 授权 停止记录 既有资料 采集条件",
    2: "独立查漏 技术机制 首次复用变更 替代方案 付费判断 证据限制",
    3: "架构 数据流 成本 许可 备用路线 执行顺序 界面 评审环境 评审发现 处理 复验计划",
    4: "风险 阈值 失败后备",
    5: "运行方式 集成 失败恢复",
    6: "独立方法 产物读回 反例 质量依据",
    7: "交付范围 限制 用户体验 换机验证 复盘",
}


DEPTH = "01 原版全貌|02 用户难点|03 底层能力|04 人群与场景|05 痛点与功能|06 市场与替代|07 亮点验证|08 付费依据|09 功能全表|10 首次复用变更|11 优先级|12 实施与验收".split(
    "|"
)


def review(n):
    return BASE + str(n) + "-review.json"


def card(n):
    return BASE + str(n) + ".json"


def history(n):
    return BASE + str(n) + "-runs.json"


def objects(x, name):
    s.require(isinstance(x, dict) and x, name + " 须为非空对象")
    return x


def strings(obj, fields):
    objects(obj, "记录")
    for k in fields:
        v = s.filled(obj.get(k), k)
        s.require(
            v not in ("未知", "无", "略", "同上", "通过", "待验", "...", "N/A", "-"),
            k + " 缺事实或依据",
        )


def read(files, path):
    s.require(path in files, "缺少 " + path)
    return json.loads(files[path], object_pairs_hook=unique)


def target(files):
    t = objects(read(files, TARGET), TARGET)
    strings(t, ["名称", "链接", "请求"])
    s.require(t.get("版本") == 6, "执行协议版本不符")
    if "清单原文" in t:
        s.require(type(t["清单原文"]) is int and t["清单原文"] == 1, "未知清单原文版本")
    return t


def coverage(one, two):
    # Freeze the observed surface before deciding what to build.
    index = objects(one.get("入口"), "入口")
    req = objects(two.get("功能"), "功能")
    seen = set()
    s.require(
        isinstance(two.get("复查入口"), list)
        and len(two["复查入口"]) == len(index)
        and set(two["复查入口"]) == set(index),
        "独立复查与首次入口不一致，回到阶段1补齐",
    )
    for key, r in req.items():
        strings(
            r,
            spec.FIELDS
            + [
                "来源",
                "入口",
                "原版版本",
                "证据等级",
                "原版依据",
                "优先级",
                "方式",
                "决策",
                "验法",
                "质量标准",
            ],
        )
        s.require("排除依据" not in r, key + " 排除只能单列")
        s.require(r["入口"] in index, key + " 缺原版入口")
        seen.add(r["入口"])
        s.require(r["决策"] in ["保留", "修改", "新增"], key + " 排除须单列")
        if r["决策"] == "修改":
            strings(r, ["变更依据"])
        s.require(r["优先级"] in ["P0", "P1", "P2"], key + " 优先级错误")
        s.require(r["方式"] in ["复用", "配置", "自研"], key + " 方式错误")
        s.require(
            r["证据等级"] in ["实测", "源码", "文档", "推断", "未知待查", "本方需求"],
            key + " 证据等级错误",
        )
        if r["证据等级"] != "实测":
            strings(r, ["限制"])
        for kind in CASES:
            strings(r.get("样本", {}).get(kind), ["输入", "预期", "依据"])
        if r.get("模型") is True:
            strings(r, ["语义标准", "反例"])
        s.require(type(r.get("模型")) == bool, key + " 须声明是否涉及模型")
    s.require(any(r["优先级"] == "P0" for r in req.values()), "缺关键能力 P0")
    for ref, why in two.get("排除", {}).items():
        s.require(ref in index and ref not in seen, "排除重复或无来源")
        strings(why, ["依据", "用户指令"])
        seen.add(ref)
    if one.get("产品形态") in VISUAL and "范围复核" in two:
        pending = compare_scope(one, two)
        for item in pending:
            if "入口" in item:
                s.require(item["入口"] not in two.get("排除", {}), "受限入口不得排除")
                seen.add(item["入口"])
    s.require(seen == set(index), "原版入口遗漏 " + str(sorted(set(index) - seen)))
    base = spec.compile_rows(req)["清单"]
    for k, row in base.items():
        row.update(方式=req[k]["方式"], 人工次数=req[k].get("人工次数"))
    return base


VISUAL = ("网页", "桌面", "移动")
DOM = "05 测试与验收/渲染页面.html"


def kind(files):
    return read(files, card(1)).get("产品形态", "未核定")


def triggers(files):
    return TARGET in files and target(files).get("逐触发") and kind(files) in VISUAL


class Controls(HTMLParser):
    interactive = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if (
            "hidden" in a
            or "disabled" in a
            or a.get("aria-disabled") == "true"
            or str(a.get("type", "")).lower() == "hidden"
        ):
            return
        if (
            tag in ("button", "input", "textarea", "select", "canvas")
            or a.get("contenteditable") in ("", "true", "plaintext-only")
            or a.get("role") in ("button", "textbox", "combobox", "slider")
            or (tag == "a" and a.get("href"))
        ):
            self.interactive = True


def check_page(html):
    parser = Controls()
    parser.feed(html)
    parser.close()
    s.require(
        parser.interactive, "网页缺可操作控件。纯文字、接口和标题不能代替应用界面"
    )


NAV_FIELDS = ("地址变化", "后退", "前进")


def navigation(two):
    review = objects(two.get("导航核对"), "导航核对")
    strings(review, ["依据"])
    keys = review.get("功能")
    s.require(isinstance(keys, list) and all(k in two["功能"] for k in keys)
              and len(set(keys)) == len(keys), "导航核对须填写不重复的功能编号数组")
    return keys


def ui_gaps(files):
    form = kind(files)
    if form == "未核定":
        return ["未核定产品形态，补齐阶段1"]
    if form not in VISUAL:
        return []
    six = read(files, card(6)) if card(6) in files else {}
    evidence = six.get("界面对照", {})
    strict = TARGET in files and target(files).get("逐项核验")
    missing = []
    two = read(files, card(2))
    nav = navigation(two) if strict and form == "网页" else []
    for k, item in two["功能"].items():
        try:
            row = evidence[k]
            strings(row, ["操作", "输入"])
            if triggers(files):
                trigger = item["样本"]["正常"]["触发"]
                s.require(row["操作"] == six["新样本实操"][k]["操作"] == trigger, "实际触发方式不符")
            s.require(row["输入"] == item["样本"]["正常"]["输入"], "对照输入不一致")
            fields = ["操作前", "操作后", "重开"]
            for side in ("原版", "本方"):
                strings(row[side], fields)
                if strict:
                    path = "05 测试与验收/" + k + "-" + side + ".json"
                    trace = objects(read(files, path), path)
                    strings(trace, ["工具", "控件", "事件", "读回依据"])
                    s.require(trace.get("端") == side and trace.get("编号") == k
                              and trace.get("输入") == row["输入"]
                              and trace.get("操作") == row["操作"]
                              and trace.get("成功") is True
                              and all(trace.get(f) == row[side][f] for f in fields),
                              "实操记录不符")
                s.require(row[side]["操作前"] != row[side]["操作后"], "未证明操作效果")
            s.require(
                row["原版"]["操作后"] == item["样本"]["正常"]["预期"],
                "操作后的业务结果不符合锁定的正常预期",
            )
            s.require(
                all(row["原版"][f] == row["本方"][f] for f in fields[1:]),
                "结果或重开状态不一致",
            )
            if strict:
                check = six["新样本实操"][k]
                strings(check, ["工具", "操作", "读回依据"])
                sample = six["新样本"][k]
                s.require(check["输入"] == sample["输入"] and check["实得"] == sample["预期"],
                          "缺新样本实操")
                if k in nav:
                    paths = six["导航实操"][k]
                    for side in ("原版", "本方"):
                        strings(paths[side], ["入口动作", "读回依据", *NAV_FIELDS])
                    s.require(all(paths["原版"][field] == paths["本方"][field] for field in NAV_FIELDS),
                              "地址变化或历史导航不一致")
        except (ValueError, TypeError, KeyError, AttributeError):
            missing.append(k)
    return missing


AREAS = (
    "创建编辑与管理",
    "导入导出与下游产物",
    "保存重开与异常恢复",
    "权限设置与版本平台",
    "共享协作与多人状态",
    "模型与外部服务",
    "套餐与付费限制",
)


def compare_scope(one, two):
    rows = objects(two.get("范围复核"), "范围复核")
    s.require(set(rows) == set(AREAS), "逐项复核全部范围 " + str(AREAS))
    known = set(one["入口"])
    mapped = set()
    pending = []
    for area in AREAS:
        row = rows[area]
        strings(row, ["依据"])
        refs = row.get("入口")
        blocked = row.get("受限")
        s.require(
            isinstance(refs, list) and isinstance(blocked, list),
            area + " 入口和受限须为数组",
        )
        s.require(set(refs) <= known, area + " 引用不存在的入口，先补第1卡")
        mapped.update(refs)
        for item in blocked:
            strings(item, ["功能", "原因", "恢复条件"])
            gap = {"范围": area, **{k: item[k] for k in ("功能", "原因", "恢复条件")}}
            if "入口" in item:
                strings(item, ["入口"])
                s.require(item["入口"] in refs, "受限入口须在同一范围登记")
                gap["入口"] = item["入口"]
            pending.append(gap)
    s.require(mapped == known, "范围复核遗漏入口 " + str(sorted(known - mapped)))
    return pending


def scope_gaps(files):
    if kind(files) not in VISUAL:
        return []
    two = read(files, card(2))
    if "范围复核" not in two:
        return [
            dict(
                范围="旧版记录",
                功能="范围未复核",
                原因="缺第2卡范围复核",
                恢复条件="按新模板补卡后逐步复验",
            )
        ]
    return compare_scope(read(files, card(1)), two)


def template(n, files):
    a = dict.fromkeys(FIELDS[n].split(), "")
    if n == 1:
        a.update(
            产品形态="网页"
            if target(files)["链接"].startswith(("https://", "http://"))
            else "未核定",
            形态依据="",
            入口={"R001": dict.fromkeys(["路径", "行为", "证据"], "")},
        )
        if target(files).get("逐操作"):
            a["入口"]["R001"].update(输入="", 预期="")
            if target(files).get("逐触发"):
                a["入口"]["R001"].update(触发="", 触发依据="")
    if n == 2:
        one = read(files, card(1))
        if kind(files) in VISUAL:
            a["范围复核"] = {area: dict(依据="", 入口=[], 受限=[]) for area in AREAS}
        if kind(files) == "网页":
            a["导航核对"] = dict(依据="", 功能=[])
        a.update(深拆=dict.fromkeys(DEPTH, ""), 复查入口=[], 排除={}, 功能={})
        for i, k in enumerate(one["入口"], 1):
            r = dict.fromkeys(
                spec.FIELDS
                + [
                    "来源",
                    "原版版本",
                    "证据等级",
                    "原版依据",
                    "优先级",
                    "方式",
                    "决策",
                    "质量标准",
                ],
                "",
            )
            r.update(
                入口=k,
                依赖="无",
                模型=False,
                样本={kind: dict(输入="", 预期="", 依据="", 依据等级="待核") for kind in CASES},
            )
            if target(files).get("逐操作"):
                entry = one["入口"][k]
                r["样本"]["正常"].update(输入=entry["输入"], 预期=entry["预期"])
                if triggers(files):
                    r["样本"]["正常"]["触发"] = entry.get("触发", "")
                if target(files).get("恢复核验"):
                    if target(files)["恢复核验"] in (2, 3):
                        r["样本"]["异常恢复"].update(观察对象="", 判据="", 动作事件="")
                    recovery = r["样本"]["异常恢复"]
                    if target(files)["恢复核验"] == 3 and kind(files) in ("网页", "命令行"):
                        recovery.update(输入="待核", 预期="待核", 恢复操作="", 恢复输入="", 恢复条件="",
                                        前置="", 触发后="", 共用=[])
                    else:
                        recovery.update(前置="", 触发后="", 恢复操作=entry["行为"],
                                        恢复输入=entry["输入"], 预期=entry["预期"], 共用=[])
            a["功能"][f"F{i:03}"] = r
        a["深拆依据"] = dict.fromkeys(DEPTH, "")
        a["倒查"] = {key: dict(结果="", 依据="", 入口="") for key in a["功能"]}
        if triggers(files):
            for row in a["倒查"].values():
                row["触发"] = ""
    if n == 3:
        fields = spec.DESIGN
        if "实现位置核验" in target(files):
            fields = [*fields, "规划说明"]
            a["实现位置格式"] = "逐行填 04 程序源码/ 下的项目相对文件路径，保留文件名中的空格和括号。规划说明不参与路径解析。"
        a.update(
            方案={
                k: dict.fromkeys(fields, "") for k in read(files, card(2))["功能"]
            },
            阻塞项=[],
            裁决="",
        )
    if n == 4:
        a.update(
            探针={
                k: dict(输入="", 预期="")
                for k, r in read(files, card(2))["功能"].items()
                if r["优先级"] == "P0"
            }
        )
    if n == 5:
        a.update(入口文件="")
        if kind(files) == "网页":
            a.update(页面文件="")
    if n == 6:
        a.update(
            新样本={
                k: dict(输入="", 预期="", 依据="", 依据等级="待核") for k in read(files, card(2))["功能"]
            }
        )
        if kind(files) in VISUAL:
            if kind(files) == "网页":
                keys = read(files, card(2)).get("导航核对", {}).get("功能", [])
                a["导航实操"] = {
                    k: {side: dict.fromkeys(["入口动作", *NAV_FIELDS, "读回依据"], "")
                        for side in ("原版", "本方")} for k in keys
                }
            a["新样本实操"] = {
                k: dict(工具="", 输入="", 操作="", 实得="", 读回依据="") for k in a["新样本"]
            }
            a["界面对照"] = {
                k: dict(
                    输入=item["样本"]["正常"]["输入"],
                    操作="",
                    原版=dict(操作前="", 操作后="", 重开=""),
                    本方=dict(操作前="", 操作后="", 重开=""),
                )
                for k, item in read(files, card(2))["功能"].items()
            }
            if triggers(files):
                for k, item in read(files, card(2))["功能"].items():
                    a["新样本"][k]["触发"] = item["样本"]["正常"]["触发"]
    if n == 7:
        a.update(交付入口="", 重开预期="", 重开依据="", 依据等级="待核")
        if new_layout(files):
            a.update(交付布局=1, 交付模式="", 案例文件=[])
        if kind(files) in VISUAL:
            a["交付重开"] = dict(工具="", 入口文件="", 操作="", 实得="", 读回依据="")
    return a


_current_scope_check = ContextVar("current_scope_check", default=None)


@contextmanager
def trusted_scope_check(resolver):
    """Custody supplies a live lookup after checking the original, identities and withdrawal."""
    token = _current_scope_check.set(resolver)
    try:
        yield
    finally:
        _current_scope_check.reset(token)


def requested_change(target, row, key, operation=None):
    strings(row, ["用户指令"])
    if "请求性质" in target:
        lookup = _current_scope_check.get()
        s.require(callable(lookup), key + " 缺受托中控当次核准的用户指令原句，目标摘要不能授权变更")
        action = operation or row.get("决策")
        s.require(action in ("排除", "新增", "修改"), key + " 范围动作待核")
        binding = dict(目标=s.digest(target), 项=key, 动作=action, 内容=s.digest(row), 原句=row["用户指令"])
        # Only the out-of-project caller chooses the resolver. Never load it from task files.
        s.require(lookup(binding) is True, key + " 当前委托、同项原句、裁决或撤回状态不符")
        return
    # Only whole clauses outside the target URL can describe extra scope.
    text = target["请求"].replace(target["链接"], "，")
    text = re.sub(r"(?:https?|file)://[^\s，。；]+", "，", text)
    clauses = {part.strip(" +：:。") for part in re.split(r"[，,。；;\n]", text)}
    quote = row["用户指令"].strip()
    s.require(quote in clauses and re.search(r"新增|增加|添加|加上|加.{1,}|修改|调整|移除|删除|去掉|不要|排除|仅保留|只做|支持|改为|改成|提供|\b(add|remove|change|include|exclude|support)\b", quote, re.I),
              key + " 缺少链接外明确改变范围的用户指令，请核实独立原句")


def verify_basis(row, label, feature=None):
    allowed = ("实测", "源码", "文档")
    if feature and feature.get("证据等级") == "本方需求":
        allowed += ("本方需求",)
    s.require((not feature or feature.get("证据等级") in allowed) and row.get("依据等级") in allowed,
              label + " 待核，保留假设和限制，重查获准的原版实测、源码或文档后补依据等级再核。不得改标签冒充补证。")


def recovery_groups(entries, features, mode=1):
    groups = {}
    pending = {}
    for key, feature in features.items():
        sample = feature["样本"]["异常恢复"]
        label = key + " 异常恢复"
        if sample.get("依据等级") == "待核":
            s.require(sample["输入"] == sample["预期"] == "待核" and sample.get("恢复条件"),
                      label + " 待核须将输入和预期写待核，依据写限制，补恢复条件")
            strings(sample, ["恢复条件"])
            pending[key] = [sample["依据"], sample["恢复条件"]]
            continue
        entry = entries[feature["入口"]]
        s.require(sample.get("恢复操作") == entry["行为"] and sample.get("恢复输入") == entry["输入"]
                  and sample["预期"] == entry["预期"],
                  label + " 须在触发后实际重做本入口的正常操作和输入，读回该项预期。无依据单列待核")
        if mode in (2, 3):
            s.require(all(isinstance(sample.get(field), str) and sample[field].strip() not in ("", "待核")
                          for field in ("观察对象", "判据", "动作事件", "输入")),
                      label + " 缺观察对象、判据、触发输入或动作事件。无依据先标待核")
            strings(sample, ["观察对象", "判据", "动作事件"])
            if mode == 3:
                strings(sample, ["前置", "触发后"])
                s.require(all(sample[k].strip() not in ("满足", "不满足", "待核") for k in ("前置","触发后")),
                          label + " 准备完成后按同一对象填原始读数，不能只填判断。缺依据列待核")
            else:
                s.require(all(sample.get(k) in ("满足", "不满足") for k in ("前置", "触发后")),
                          label + " 前置与触发后只填满足或不满足，按同一对象是否达到正常预期判断。无据标待核")
            group = sample["输入"].strip()
        else:
            strings(sample, ["前置", "触发后"])
            s.require("待核" not in (sample["前置"], sample["输入"], sample["触发后"])
                      and sample["触发后"].strip() != sample["预期"].strip(),
                      label + " 需可区分的受阻与恢复读数，无法区分则留待核")
            group = tuple(sample[k].strip() for k in ("前置", "触发后"))
        groups.setdefault(group, []).append(key)
    for keys in groups.values():
        for key in keys:
            scope = features[key]["样本"]["异常恢复"].get("共用", [])
            s.require(isinstance(scope, list) and all(isinstance(k, str) for k in scope) and sorted(scope) == (sorted(keys) if len(keys) > 1 else []),
                      key + " 异常恢复共用范围不符，各项共用填 " + str(keys if len(keys)>1 else []))
    return pending, list(groups.values())


def check_design_paths(files, card_data):
    task = target(files)
    if "实现位置核验" not in task:
        return
    design = objects(card_data.get("方案"), "方案")
    features = read(files, card(2))["功能"]
    s.require(set(design) == set(features), "设计方案须与功能逐项对应")
    for key, row in design.items():
        implementation_paths(task, objects(row, key), key)


def contract(files, n):
    t = target(files)
    a = objects(read(files, card(n)), card(n))
    strings(a, FIELDS[n].split())
    if n == 1:
        if t.get("界面核验") or "产品形态" in a:
            s.require(
                a.get("产品形态") in (*VISUAL, "命令行", "接口", "库"),
                "产品形态须按原版填网页、桌面、移动、命令行、接口或库",
            )
            strings(a, ["形态依据"])
        for v in objects(a.get("入口"), "入口").values():
            strings(v, ["路径", "行为", "证据"])
            if t.get("逐操作"):
                s.require(all(isinstance(v.get(k), str) and v[k].strip() for k in ("输入", "预期")),
                          "按独立用户操作分入口，每项填输入和预期，受限填待核")
                if (v["输入"], v["预期"]) != ("待核", "待核"):
                    strings(v, ["输入", "预期"])
                    if triggers(files):
                        strings(v, ["触发", "触发依据"])
                        s.require(v["触发"] != "待核" and v["触发依据"] != "待核",
                                  "触发须说明用户如何使操作生效。无依据按受限入口处理")
        s.require(
            len({(v["路径"], v["行为"], v.get("触发") if triggers(files) else None) for v in a["入口"].values()}) == len(a["入口"]),
            "重复入口行为",
        )
    if n == 2:
        strings(a.get("深拆"), DEPTH)
        coverage(read(files, card(1)), a)
        if t.get("逐操作"):
            entries = read(files, card(1))["入口"]
            for key, feature in a["功能"].items():
                entry = entries[feature["入口"]]
                normal = feature["样本"]["正常"]
                if triggers(files):
                    s.require(entry.get("触发") and entry["触发"] == normal.get("触发") == a.get("倒查", {}).get(key, {}).get("触发"),
                              key + " 正常样本和独立倒查须对应第1卡触发。漏列其他方式时回第1卡补入口")
                s.require(all(entry[k] != "待核" and entry[k] == normal[k] for k in ("输入", "预期")),
                          key + " 正常样本须对应第1卡独立操作的输入和预期，受限项单列，核对原版后再补")
        pending = {}
        if t.get("恢复核验"):
            pending, _ = recovery_groups(read(files, card(1))["入口"], a["功能"], t["恢复核验"])
        if t.get("逐例依据"):
            for key, feature in a["功能"].items():
                for case in CASES:
                    if case == "异常恢复" and key in pending:
                        continue
                    verify_basis(feature["样本"][case], key + "/" + case, feature)
        if t.get("逐项核验"):
            strings(a.get("深拆依据"), DEPTH)
            if kind(files) == "网页":
                navigation(a)
            review = objects(a.get("倒查"), "倒查")
            s.require(review.keys() == a["功能"].keys(), "倒查与功能差异 " + str(sorted(review.keys() ^ a["功能"].keys())))
            for key, row in review.items():
                strings(row, ["结果", "依据", "入口"])
                feature = a["功能"][key]
                s.require(row["入口"] == feature["入口"], key + " 倒查入口不符")
                if feature["决策"] in ("修改", "新增") or feature["证据等级"] == "本方需求":
                    requested_change(t, feature, key)
            for key, exclusion in a.get("排除", {}).items():
                requested_change(t, exclusion, key, "排除")
        if kind(files) in VISUAL and (t.get("范围核验") or "范围复核" in a):
            compare_scope(read(files, card(1)), a)
    if n >= 3:
        two = read(files, card(2))
        req = two["功能"]
        if n == 3:
            rows = coverage(read(files, card(1)), two)
            design = objects(a.get("方案"), "方案")
            check_design_paths(files, a)
            for d in design.values():
                strings(d, spec.DESIGN)
            issues = spec.gaps(rows, req, design)
            s.require(not issues, "方案缺口 " + str(issues))
            s.require(
                a.get("裁决") == "通过" and a.get("阻塞项") == [], "须审核并解决阻塞项"
            )
        if n == 4:
            p = objects(a.get("探针"), "探针")
            s.require(
                set(p) == {k for k, v in req.items() if v["优先级"] == "P0"},
                "探针须覆盖每个 P0",
            )
            for r in p.values():
                strings(r, ["输入", "预期"])
        if n == 5:
            if kind(files) == "网页":
                strings(a, ["页面文件"])
                page = a["页面文件"]
                s.require(
                    (page.startswith(s.CODE) or page == DOM)
                    and page.endswith((".html", ".htm"))
                    and ".." not in PurePosixPath(page).parts
                    and page in files,
                    "缺少实际网页或渲染页面",
                )
                check_page(files[page])
            strings(a, ["入口文件"])
            path = a["入口文件"]
            s.require(
                path.startswith(s.CODE)
                and ".." not in PurePosixPath(path).parts
                and files.get(path, "").strip(),
                "启动入口不存在",
            )
        if n == 6:
            new = objects(a.get("新样本"), "新样本")
            s.require(set(new) == set(req), "新样本不全")
            for k, v in new.items():
                strings(v, ["输入", "预期", "依据"])
                if triggers(files):
                    s.require(v.get("触发") == req[k]["样本"]["正常"]["触发"], k + " 新样本改变了触发方式")
                if t.get("逐例依据"):
                    verify_basis(v, k + "/新样本", req[k])
                s.require(
                    v["输入"].strip()
                    not in {r["输入"].strip() for r in req[k]["样本"].values()},
                    k + " 重复样本",
                )
                if req[k]["模型"]:
                    strings(v, ["实际模型", "语义实测", "反例实测", "调用回执"])
                    path = v["调用回执"]
                    s.require(
                        path.startswith("05 测试与验收/")
                        and path.endswith(".json")
                        and ".." not in PurePosixPath(path).parts,
                        "需要脱敏调用回执",
                    )
                    receipt = read(files, path)
                    strings(
                        receipt,
                        ["调用标识", "模型", "输入摘要", "输出摘要", "判定依据"],
                    )
                    s.require(
                        receipt["模型"] == v["实际模型"]
                        and all(
                            re.fullmatch("[0-9a-f]{64}", receipt[k])
                            for k in ["输入摘要", "输出摘要"]
                        ),
                        "回执模型或内容摘要不符",
                    )
                    s.require(
                        v.get("真实调用") is True and v.get("质量达标") is True,
                        k + " 缺实际模型或语义证据",
                    )
        if n == 7:
            strings(a, ["重开预期"])
            if t.get("逐例依据"):
                strings(a, ["重开依据"])
                verify_basis(a, "交付重开")
            for path in DOCS:
                s.doc(files, path, s.FIELDS if path == s.REPORT else s.DOCS[path])
    return a


def interface_entry(files, n):
    if n == 7 and new_layout(files, read(files, card(7))):
        return release_entry(files)
    if n < 5 or kind(files) != "网页":
        return None
    item = read(files, card(5))
    page = item["页面文件"]
    return item["入口文件"] if page == DOM else page


def development_expected(files):
    outputs = {}
    for key, row in read(files, card(2))["功能"].items():
        outputs[key] = {kind: row["样本"][kind]["预期"] for kind in CASES}
        if triggers(files):
            outputs[key]["正常"] = {row["样本"]["正常"]["触发"]: outputs[key]["正常"]}
        if target(files).get("恢复核验"):
            case = row["样本"]["异常恢复"]
            if case["依据等级"] == "待核":
                del outputs[key]["异常恢复"]
            elif target(files)["恢复核验"] == 3:
                obj = case["观察对象"]
                outputs[key]["异常恢复"] = dict(前置={obj: case["前置"]}, 触发后={obj: case["触发后"]},
                    恢复后={obj: case["预期"]}, 事件=[case["动作事件"]])
            elif target(files)["恢复核验"] == 2:
                outputs[key]["异常恢复"] = dict(前置=case["前置"], 触发后=case["触发后"],
                    恢复后="满足", 实得=case["预期"], 事件=[case["动作事件"]])
            else:
                outputs[key]["异常恢复"] = dict(前置=case["前置"], 触发后=case["触发后"], 恢复后=case["预期"])
    return outputs


def expected(files, n):
    a = read(files, card(n))
    if n == 4:
        return {k: v["预期"] for k, v in a["探针"].items()}
    if n == 5:
        return development_expected(files)
    if n == 6:
        if triggers(files):
            return {k: {v["触发"]: v["预期"]} for k, v in a["新样本"].items()}
        return {k: v["预期"] for k, v in a["新样本"].items()}
    return {"重开": a["重开预期"]}


def sample_lock(files, n):
    if n == 5 and target(files).get("恢复核验"):
        result = {}
        additive = target(files).get("补证锁")
        entries = read(files, card(1))["入口"] if additive else {}
        for key, row in read(files, card(2))["功能"].items():
            samples = row["样本"]
            if additive:
                entry = entries[row["入口"]]
                basis, fixed = {}, {}
                for name in CASES:
                    sample = samples[name]
                    if name == "异常恢复" and sample["依据等级"] == "待核":
                        continue
                    basis[name] = {k: sample[k] for k in ("依据", "依据等级", "原版读回") if k in sample}
                    fixed[name] = {k: val for k, val in sample.items() if k not in basis[name] and k != "共用"}
                recovery = fixed.pop("异常恢复", None)
                result[key] = {"基础": s.digest([row["入口"], entry["路径"], entry["行为"], fixed]), "证据": basis}
                if recovery is not None:
                    result[key]["恢复"] = s.digest(recovery)
                continue
            result[key] = {"基础": s.digest([row["入口"], samples["正常"], samples["保存重开"]])}
            if samples["异常恢复"]["依据等级"] != "待核":
                result[key]["恢复"] = s.digest({k: v for k, v in samples["异常恢复"].items() if k != "共用"})
        return result
    if n == 5:
        return {
            k: s.digest([row["入口"], [[row["样本"][case][field] for field in ("输入", "预期")] for case in CASES]])
            for k, row in read(files, card(2))["功能"].items()
        }
    if n == 6:
        fields = ("输入", "预期", "触发") if triggers(files) else ("输入", "预期")
        return {k: s.digest([row[field] for field in fields]) for k, row in read(files, card(6))["新样本"].items()}
    return {}


def supplemented(prior, current):
    if not isinstance(prior, dict) or not isinstance(current, dict) or "证据" not in prior:
        return False
    if any(current.get(k) != val for k, val in prior.items() if k != "证据"):
        return False
    if not isinstance(prior["证据"], dict) or not {"正常", "保存重开"} <= prior["证据"].keys():
        return False
    for name, old in prior["证据"].items():
        new = current["证据"].get(name)
        if not new or not isinstance(old, dict) or not isinstance(old.get("依据"), str) or "依据等级" not in old:
            return False
        if ("原版读回" in old and new.get("原版读回") != old["原版读回"]):
            return False
        added = new["依据"].startswith(old["依据"] + "\n") and new["依据"][len(old["依据"]):].strip()
        if new["依据"] != old["依据"] and not added:
            return False
        if new["依据等级"] != old["依据等级"] and not (
                old["依据等级"] in ("源码", "文档") and new["依据等级"] == "实测" and added):
            return False
    return True


def check_samples(files, n, runs):
    lock = sample_lock(files, n)
    if n in (5, 6) and target(files).get("逐项核验"):
        for r in runs:
            old = objects(r.get("样本锁"), "样本锁")
            changed = [k for k, prior in old.items() if prior != lock.get(k) and not (
                n == 5 and target(files).get("恢复核验") and k in lock
                and (supplemented(prior, lock[k]) if target(files).get("补证锁") else
                     prior == {"基础": lock[k]["基础"]} and "恢复" in lock[k]))]
            s.require(not changed, "原样本或功能变化，恢复后回归 " + str(changed))
    return lock


def differences(wanted, got):
    missing, extra, wrong = [], [], {}

    def compare(expected, actual, prefix):
        for key, value in expected.items():
            name = prefix + key
            if key not in actual:
                missing.append(name)
            elif isinstance(value, dict) and isinstance(actual[key], dict):
                compare(value, actual[key], name + "/")
            elif value != actual[key]:
                wrong[name] = "结果不符"
        extra.extend(prefix + key for key in actual if key not in expected)

    compare(wanted, got if isinstance(got, dict) else {}, "")
    return dict(缺失=missing, 不符=wrong, 多余=extra)


def checklist(files, n, report):
    two = read(files, card(2))
    rows = two["功能"]
    nav = two.get("导航核对", {}).get("功能", [])
    tasks = {}
    for key in spec.compile_rows(rows)["顺序"]:
        row = rows[key]
        steps = []
        if n < 5:
            steps.append("按原样本验证" if n == 4 else "审核方案与风险")
        elif n == 5:
            steps.append("独立验证新样本")
        if key in report["原版未覆盖"]:
            pending = report.get("异常恢复核对", {}).get("待核", {}).get(key, [])
            reason = row.get("限制") or " · ".join(pending) or "核对未覆盖的样本和原版依据"
            steps.append("补原版实测 · " + reason)
        if key in report["界面未覆盖"]:
            steps.append("补双端操作与读回")
            if key in nav:
                steps.append("核对真实入口、地址变化、后退和前进")
        tasks[key] = dict(名称=row["名称"], 优先级=row["优先级"], 入口=row["入口"],
                          操作=row["操作"], 验法=row["验法"], 待办=steps)
    return tasks


def probe_files(files):
    return {k: body for k, body in files.items() if k.startswith("02 技术设计/探针依赖/")}


def environment(files, n):
    path = BASE + str(n) + "-环境.json"
    if path not in files:
        return {}
    receipt = objects(read(files, path), path)
    fields = ["能力", "变化", "核验动作", "读回", "原生记录摘要"]
    strings(receipt, fields)
    s.require(re.fullmatch("[0-9a-f]{64}", receipt["原生记录摘要"]), "需脱敏原生记录的 SHA-256")
    return {field: receipt[field] for field in fields}


PACKAGE = project_layout.RELEASE
ARTIFACT = PACKAGE + "成品/"
CASES_FOLDER = PACKAGE + "案例/"


def new_layout(files, seven=None):
    return (project_layout.LAYOUT_MARK in files.get(project_layout.OVERVIEW, "")
            or seven is not None and ("交付布局" in seven or "交付模式" in seven))


def classified_delivery(files, seven, manual):
    mode = seven.get("交付模式")
    s.require(type(seven.get("交付布局")) is int and seven["交付布局"] == 1
              and mode in ("源码", "成品"), "第7卡须明确交付布局和源码或成品模式")
    seen = {name: body for name, body in files.items()
            if (project_layout.path_key(name).startswith(project_layout.path_key(PACKAGE))
                or project_layout.path_key(name) == project_layout.path_key(PACKAGE.rstrip("/")))}
    project_layout.portable_paths([*seen, *(name for name in (VERSION, project_layout.OVERVIEW)
                                           if name not in seen)])
    cases = seven.get("案例文件", [])
    s.require(isinstance(cases, list) and all(
        isinstance(path, str) and path.startswith(CASES_FOLDER) and path in seen for path in cases
    ) and len(set(cases)) == len(cases), "第7卡案例文件须逐项指向已确认的案例原件")
    notes = seven.get("交付说明文件", [])
    s.require(isinstance(notes, list) and all(
        isinstance(path, str) and project_layout.delivery_note_path(path)
        and isinstance(seen.get(path), str) and project_layout.readable_note(seen[path]) for path in notes
    ) and len(set(notes)) == len(notes), "交付说明文件须指向实际可读的07说明")
    entry = seven.get("交付入口", "")
    dependencies = seven.get("交付依赖", [])
    s.require(isinstance(dependencies, list) and all(isinstance(path, str) for path in dependencies),
              "交付依赖须为明确的文件路径")
    s.require(entry not in cases and not set(cases).intersection(dependencies), "案例与启动入口或运行依赖冲突")
    documents = {VERSION, project_layout.OVERVIEW, *notes}
    s.require(entry not in documents and not documents.intersection(dependencies), "交付说明与启动入口或运行依赖冲突")
    payload = {}
    for path, body in seen.items():
        if path in documents or path in cases:
            continue
        s.require(path.startswith(ARTIFACT), "07 交付文件未归类：" + path)
        payload[path] = body
    dependency_root = payload if mode == "成品" else {
        path for path in files if path.startswith(s.CODE)
    }
    s.require(all(path in dependency_root for path in dependencies), "交付依赖缺失或超出实际运行载荷")
    lines = [line.strip() for line in manual.splitlines() if line.lstrip().startswith("交付入口 ")]
    if mode == "源码":
        s.require(entry == "" and not payload and not any(PACKAGE in line for line in lines),
                  "源码模式与 07 成品或入口说明冲突")
        source = read(files, card(5))["入口文件"]
        s.require(isinstance(source, str) and source.startswith(s.CODE) and source in files,
                  "源码模式缺少第5卡真实入口")
        project_layout.portable_paths([source])
        s.require(not lines or lines == ["交付入口 " + source], "源码入口与使用说明冲突")
        return "", {}
    s.require(isinstance(entry, str) and entry in payload, "成品模式须指定实际 07 成品入口")
    s.require(lines == ["交付入口 " + entry], "成品入口与使用说明冲突")
    return entry, payload


def delivery(files):
    seven = read(files, card(7))
    entry = seven.get("交付入口", "")
    manual = files[MANUAL]
    if new_layout(files, seven):
        return classified_delivery(files, seven, manual)
    payload = {}
    seen = {}
    for path, body in files.items():
        if not path.startswith(PACKAGE) or path == VERSION:
            continue
        parts = path.split("/")
        if "__pycache__" in parts or parts[-1] == ".DS_Store":
            continue
        for idx, part in enumerate(parts):
            s.require(part and part not in (".", "..") and not part.endswith((" ", "."))
                      and not re.search(r'[\\:\x00-\x1f]', part), "交付路径不规范")
            sub = "/".join(parts[:idx + 1])
            key = unicodedata.normalize("NFC", sub).casefold()
            value = (sub, idx == len(parts)-1)
            s.require(seen.setdefault(key, value) == value and key != VERSION.casefold(), "交付路径冲突")
        if entry != "" or path != project_layout.OVERVIEW or not project_layout.generated_overview(body):
            payload[path] = body
    if not payload and entry == "" and PACKAGE[:-1] not in manual:
        return "", {}
    s.require(isinstance(entry, str) and entry in payload, "第7卡须指定现有07交付入口")
    lines = [line for line in manual.splitlines() if line.startswith("交付入口 ")]
    s.require(lines == ["交付入口 " + entry], "使用说明须独立一行写 交付入口 加空格和同一路径")
    return entry, payload


def release_entry(files):
    entry, _ = delivery(files)
    return entry or read(files, card(5))["入口文件"]


def material(files, n, prior, *, _legacy=False):
    a = contract(files, n)
    pins = {TARGET: target(files), card(n): a}
    if n >= 4:
        path = SCRIPTS[n]
        s.require(files.get(path, "").strip(), "缺少 " + path)
        pins[path] = files[path]
        if n == 4:
            pins.update(probe_files(files))
        receipt = environment(files, n)
        if receipt:
            pins["环境"] = receipt
        if n >= 5:
            # Legacy source discovery included every .command, even inside delivery.
            pins.update({k:t for k,t in s.sources(files).items() if _legacy or not k.startswith(PACKAGE)})
        if n == 5 and a.get("页面文件") == DOM:
            pins[DOM] = files[DOM]
        if n == 6:
            pins.update(
                {
                    k: v
                    for k, v in files.items()
                    if k.startswith("05 测试与验收/")
                    and k not in (SCRIPTS[7], s.TEST, "05 测试与验收/回归样本.json")
                }
            )
        if n == 7:
            pins.update({k: files[k] for k in DOCS})
            if not _legacy:
                entry, payload = delivery(files)
                pins["交付绑定1"] = [entry or "04", {k: sha(s.raw(v)) for k,v in payload.items()}]
                if new_layout(files, a):
                    pins["交付材料"] = {path: sha(s.raw(files[path])) for path in files
                                      if path.startswith(PACKAGE) and path not in payload and path != VERSION}
    return s.digest([6, n, prior, pins])


def approval(files, n, stamp):
    result = {"摘要": stamp}
    if n == 3 and "清单原文" not in target(files):
        # Old checks could not approve an unexplained trim. Require a fresh next.
        design = read(files, card(3))["方案"]
        for key, row in read(files, card(2))["功能"].items():
            if ("排除依据" not in row
                    and any(row[f] != row[f].strip() for f in spec.VERBATIM)
                    and not design[key].get("变更依据", "").strip()):
                result["清单核对"] = "四字段原文"
                break
    if n == 2 and target(files).get("逐项核验"):
        previous = [read(files, review(n))] if review(n) in files else []
        result["样本锁"] = check_samples(files, 5, previous)
    return result


def checked_run_stamp(files, n, prior, stamp, runs):
    s.require(isinstance(runs, list) and runs, "缺运行回执")
    previous = None
    for item in runs:
        s.require(
            type(item.get("通过")) == bool
            and item.get("复测自") == (s.digest(previous) if previous else ""),
            "运行记录缺损或复测链中断",
        )
        if n == 4 and target(files).get("顺序核验") and item["通过"]:
            s.require(
                item.get("过早源码") == [], "首次技术验证前已存在正式源码或顺序证据缺失"
            )
        if previous and not previous["通过"]:
            strings(item, ["修复"])
            if "执行依据" in previous:
                s.require(item.get("执行依据") and item["执行依据"] != previous["执行依据"],
                          "执行依据未变，不能空重试")
        previous = item
    last = runs[-1]
    check_samples(files, n, runs)
    if n in (5, 6) and last["版本"] != stamp and any(
        k.startswith(PACKAGE) and k.endswith(".command") for k in files
    ):
        # Preserve an existing exact legacy lock. Never recalculate an older receipt.
        stamp = material(files, n, prior, _legacy=True)
    return stamp


def consecutive_failures(files, n, prior, runs):
    """Only current, linked executions count. No inference about their cause."""
    stamp = checked_run_stamp(files, n, prior, material(files, n, prior), runs)
    s.require(runs[-1]["版本"] == stamp, "版本变化")
    count = 0
    for row in reversed(runs):
        if row["通过"] or row.get("撤除成品") == "未运行":
            break
        s.require(type(row["时间"]) is int and row["时间"] > 0
                  and isinstance(row["样本锁"], dict) and isinstance(row["修复"], str)
                  and isinstance(row["撤除成品"], str) and row["撤除成品"].strip()
                  and (row["实得"] is None or isinstance(row["实得"], dict)), "复测记录缺损")
        s.require(type(row.get("退出码")) is int and all(
            re.fullmatch("[0-9a-f]{64}", row[key]) for key in ("版本", "日志摘要", "执行依据")
        ), "缺少运行依据")
        count += 1
    return count


def tool_expectations(files, n):
    if n not in (5, 6):
        return {}
    card_data = read(files, card(n))
    declarations = card_data.get("工具验收")
    if declarations is None:
        return {}
    declarations = objects(declarations, "逐项工具验收")
    samples = (card_data["新样本"] if n == 6 else
               {key: feature["样本"]["正常"] for key, feature in read(files, card(2))["功能"].items()})
    s.require(declarations.keys() <= samples.keys(), "工具验收须关联当前功能")
    result = {}
    for key, rows in declarations.items():
        s.require(type(rows) is list and len(rows) == 1 and type(rows[0]) is dict,
                  key + " 当前只支持一个对应同版锁定预期的工具事实")
        row = rows[0]
        result[key] = {"事实": s.filled(row.get("待核事实"), "待核事实"), "预期": samples[key]["预期"]}
    return result


def check_tool_findings(files, n, findings):
    expected = tool_expectations(files, n)
    if not expected:
        return
    s.require(type(findings) is list and len(findings) == len(expected),
              "有工具验收声明，缺逐项工具实得回执，当前未核")
    observed = {row["功能"]: row for row in findings}
    s.require(observed.keys() == expected.keys(), "工具回件与当前功能映射不齐")
    for key, item in expected.items():
        row = observed[key]
        s.require(row.get("事实") == item["事实"] and row.get("预期") == item["预期"]
                  and row.get("实得") == item["预期"] and row.get("符合预期") is True
                  and all(isinstance(row.get(k), str) and re.fullmatch("[0-9a-f]{64}", row[k])
                          for k in ("计划", "原回执", "工具阶段")),
                  key + " 工具实得待核或与同版锁定预期不符")


def proof(files, n, prior, *, _old_seven=False):
    stamp = material(files, n, prior, _legacy=_old_seven)
    if n < 4:
        s.require(
            read(files, review(n)) == approval(files, n, stamp),
            "上游材料或审核版本变化，复核后 next",
        )
        return stamp
    runs = read(files, history(n))
    stamp = checked_run_stamp(files, n, prior, stamp, runs)
    last = runs[-1]
    check_tool_findings(files, n, last.get("逐项工具实测"))
    if n == 4 and not last["通过"] and last.get("过早源码"):
        raise ValueError("首次验证前出现正式源码，保存为技术原型后独立 run --fix 复测")
    package = n == 7 and not _old_seven and delivery(files)[0]
    if package:
        controls = last.get("撤除对照", {})
        for key in ("整包", "入口"):
            trial = controls.get(key, {})
            s.require(type(trial.get("退出码")) is int
                      and re.fullmatch("[0-9a-f]{64}", trial.get("日志摘要", ""))
                      and trial.get("不匹配字段") == sorted(expected(files, n)),
                      "缺交付撤除对照记录 " + key)
        s.require(last.get("交付入口") == package and last.get("撤除交付入口") == "不能通过"
                  and re.fullmatch("[0-9a-f]{64}", last.get("二次日志摘要",""))
                  and last.get("二次重开") == dict(退出码=0, 实得=expected(files, n)), "交付目录重开或撤入口对照缺失")
    elif interface_entry(files, n):
        s.require(last.get("撤除界面入口") == "不能通过", "撤除界面入口对照未通过或缺失，检查是否运行实际页面后重测")
    s.require(last["版本"] == stamp, "版本变化，重跑第" + str(n) + "阶段")
    s.require(
        last["通过"] is True
        and last["退出码"] == 0
        and last["实得"] == expected(files, n)
        and (n == 4 or last.get("撤除成品") == "不能通过"),
        "结果未通过，修复后原样重测",
    )
    s.require(re.fullmatch("[0-9a-f]{64}", last["日志摘要"]) is not None, "缺日志摘要")
    return s.digest([stamp, runs])


def judge(files, limit=7):
    records = []
    prior = ""
    for n in range(1, limit + 1):
        try:
            stamp = proof(files, n, prior)
        except (KeyError, ValueError, TypeError, IndexError, AttributeError) as err:
            return records, f"{STEPS[n - 1]} · {err}"
        prior = stamp
        records.append(dict(阶段=n, 摘要=stamp, 结论="通过"))
    return records, ""


def gaps(files):
    two = read(files, card(2))
    return [k for k, r in two["功能"].items() if r["证据等级"] != "实测"] + list(
        two.get("排除", {})
    )


def omission_matches(row, observed):
    case = row["异常恢复"]
    without = {**case, "恢复后": case["触发后"]}
    if "事件" in case and "实得" not in case:
        without.update(事件=[])
    elif "事件" in case:
        # Even a correct rejection can leave the observed state unchanged.
        if not isinstance(observed, dict) or not isinstance(observed.get("异常恢复"), dict):
            return False
        value = observed["异常恢复"].get("实得")
        if not isinstance(value, str) or not value.strip() or (value == case["实得"]) != (case["触发后"] == "满足"):
            return False
        without.update(实得=value, 事件=[])
    return observed == {**row, "异常恢复": without}


def evidence(files, n):
    if n < 2:
        return {"原版未覆盖": [], "界面未覆盖": [], "范围待核": []}
    missing = ui_gaps(files)
    if n == 7 and kind(files) in VISUAL and target(files).get("逐项核验"):
        seven = read(files, card(7))
        try:
            trace = seven["交付重开"]
            strings(trace, ["工具", "操作", "读回依据"])
            five = read(files, card(5))
            if new_layout(files, seven):
                entry = release_entry(files)
            else:
                entry = five["页面文件"] if kind(files) == "网页" and "页面文件" in five else five["入口文件"]
            s.require(trace["入口文件"] == entry
                      and trace["实得"] == seven["重开预期"], "交付入口重开未核实")
        except (ValueError, TypeError, KeyError):
            missing.append("第7卡交付重开")
    original = gaps(files)
    if target(files).get("逐例依据"):
        features = read(files, card(2))["功能"]
        new = read(files, card(6))["新样本"] if n >= 6 else {}
        reopen = n >= 7 and read(files, card(7)).get("依据等级") != "实测"
        for key, feature in features.items():
            cases = [feature["样本"][case] for case in CASES]
            if key in new:
                cases.append(new[key])
            if key not in original and (reopen or any(c.get("依据等级") != "实测" for c in cases)):
                original.append(key)
    report = {"原版未覆盖": original, "界面未覆盖": missing, "范围待核": scope_gaps(files)}
    if target(files).get("恢复核验"):
        pending, groups = recovery_groups(read(files, card(1))["入口"], features, target(files)["恢复核验"])
        runs = read(files, history(5)) if n >= 5 and history(5) in files else []
        verified = [key for group in groups for key in group] if runs and runs[-1]["通过"] else []
        contrast = runs[-1].get("省略恢复") if verified else None
        actual = contrast["实得"] if contrast and contrast["退出码"] == 0 else {}
        wanted = expected(files, 5) if verified else {}
        different = []
        for key in verified:
            if omission_matches(wanted[key], actual.get(key)):
                different.append(key)
            elif key not in original:
                original.append(key)
        report["异常恢复核对"] = dict(登记条数=len(features), 三段读数相符=verified, 待核=pending,
                                  省略恢复能区分=different, 省略恢复仍未区分=sorted(set(verified)-set(different)),
                                  共用读数=[keys for keys in groups if len(keys) > 1],
                                  说明="按操作核对读数，不代表独立异常种数或真实界面覆盖")
        if target(files)["恢复核验"] == 3:
            detail = report["异常恢复核对"]
            detail["共用触发"] = detail.pop("共用读数")
            detail["脚本事件及省略读数相符"] = detail.pop("省略恢复能区分")
            detail["业务待核"] = []
            for k in verified:
                case = features[k]["样本"]["异常恢复"]
                raw = wanted[k]["异常恢复"]
                if (k not in different or k in missing or k in original or case["依据等级"] != "实测"
                        or case.get("原版读回") != [raw[field] for field in ("前置", "触发后", "恢复后")]):
                    detail["业务待核"].append(k)
                    if k not in original:
                        original.append(k)
            detail["说明"] = "只列脚本记录。事件和省略读数相符不能证明业务恢复。按共用触发分组，逐项核对原版三次读数、同一实例和操作轨迹，禁止按记录数报恢复通过率。"
        elif target(files)["恢复核验"] == 2:
            detail = report["异常恢复核对"]
            detail["共用触发"] = detail.pop("共用读数")
            detail["保持符合预期"] = [k for k in different if wanted[k]["异常恢复"]["触发后"] == "满足"]
            detail["变为符合预期"] = [k for k in different if wanted[k]["异常恢复"]["触发后"] == "不满足"]
            detail["说明"] = "按同一判据与事件核对。保持符合不计状态修复。需另核事件来源，脚本记录不是界面实操。"
    return report


def outstanding(report):
    return (
        ["省略恢复对照未证实 " + k + " 核对驱动开关和同口径读数，修复后重跑第5卡"
         for k in report.get("异常恢复核对", {}).get("省略恢复仍未区分", [])]
        + ["业务恢复待核 " + k + " 复核原版同对象三次读数和实际操作，脚本事件不能替代"
           for k in report.get("异常恢复核对", {}).get("业务待核", [])]
        + ["异常恢复待核 " + k + " " + " ".join(reason)
         for k, reason in report.get("异常恢复核对", {}).get("待核", {}).items()]
        + ["原版未覆盖 " + key for key in report["原版未覆盖"]]
        + ["界面未覆盖 " + key for key in report["界面未覆盖"]]
        + ["范围待核 " + row["范围"] + " · " + row["功能"] for row in report["范围待核"]]
    )


def complete(report):
    return report["有效阶段"] == 7 and not outstanding(report)


def feature_rows(files, n, report):
    if n < 2:
        return {}
    rows = coverage(read(files, card(1)), read(files, card(2)))
    if "清单原文" not in target(files):
        # Historical registers and regression cases are bound to the trimmed values.
        for row in rows.values():
            for field in spec.VERBATIM:
                row[field] = row[field].strip()
    unverified = set(report["原版未覆盖"]) | set(report["界面未覆盖"])
    for key, row in rows.items():
        if n >= 5:
            row["开发"] = "完成"
        if n >= 6:
            row.update(验收="部分通过" if key in unverified else "通过", 证据=s.TEST)
    return rows


def template_stats(files, report):
    """Read locked declarations without changing the historical register or case stamps."""
    from coordination import metrics, reusable

    n = report["有效阶段"]
    if n < 6:
        return {"未统计": "待第六阶段及回归证据核实"}
    if n == 6:  # verdict already validates the full register at stage seven.
        try:
            s.require(len(validate(files)) == n, "阶段不符")
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            return {"未统计": "阶段、清单或回归证据待核"}
    rows = read(files, DATA)
    two = read(files, card(2))
    declarations = two["功能"]
    excluded = two.get("排除", {}).keys() - rows.keys()
    reasons = {}

    def note(keys, reason):
        for key in keys:
            reasons.setdefault(key, []).append(reason)

    note(set(report["原版未覆盖"]) - excluded, "原版未覆盖")
    note(report["界面未覆盖"], "界面未覆盖")
    recovery = report.get("异常恢复核对", {})
    for field in ("待核", "业务待核", "省略恢复仍未区分"):
        note(recovery.get(field, ()), "异常恢复" + field)
    for item in report["范围待核"]:
        affected = {k for k, r in declarations.items() if r["入口"] == item.get("入口")}
        if not affected:
            return {"未统计": "范围待核，无法定位具体功能"}
        note(affected, "范围待核")
    if reasons.keys() - rows.keys():
        return {"未统计": "未覆盖范围无法定位到功能"}

    hits, pending = [], {}
    for key, row in rows.items():
        if row["方式"] not in ("复用", "配置"):
            continue
        entry = declarations[key]
        count = entry.get("人工次数")
        if type(count) is not int:
            note([key], "人工次数未核")
        if entry.get("人工", "") != "" or row["人工"]:
            note([key], "人工待办未清")
        if key not in reasons and count != 0:
            continue
        for field in ("模板", "模板版本"):
            try:
                strings(entry, [field])
            except ValueError:
                note([key], field + "缺失或占位")
                continue
            value = entry[field].strip()
            if (not any(c.isalnum() for c in value)
                    or re.match(r"待核|待填|未填|未验证|未确定|未知|占位|待定|待补|待确认|待验证", value)
                    or value.casefold() in {"n/a", "none", "null", "unknown", "tbd", "todo", "fixme"}):
                note([key], field + "缺失或占位")
            elif field == "模板版本" and value.casefold() in {
                    "head", "latest", "main", "master", "develop", "当前版本", "当前", "最新版", "最新"}:
                note([key], "模板版本未固定")
        if key in reasons:
            pending[key] = "、".join(dict.fromkeys(reasons[key]))
            continue
        name, version = (entry[f].strip() for f in ("模板", "模板版本"))
        row.update(模板=name, 模板版本=version)
        if reusable(row):
            hits.append(key)
    return {"口径": "按第二卡声明和程序验收统计，限登记零次人工。待核项仍在分母。声明比例不证明实际采用，也不能作为实际采用率的下限，后续人工增量与独审另核。",
            "计入": sorted(hits), "待核": sorted(pending), "待核原因": pending,
            "总数": len(rows), "统计": metrics(rows, pending=pending, declared=True)}


def verdict(files):
    records, why = judge(files)
    n = len(records)
    if n == 7:
        try:
            validate(files)
        except (KeyError, ValueError, IndexError, TypeError, AttributeError) as error:
            n, why = 5, "证据汇总不符，核查后 next · " + str(error)
    report = evidence(files, n)
    missing, ui, pending = report["原版未覆盖"], report["界面未覆盖"], report["范围待核"]
    status = (
        "执行中"
        if n < 7
        else (
            "部分通过，界面对照未完成"
            if ui
            else "部分通过，原版未完整实测"
            if missing
            else "部分通过，范围尚未核清"
            if pending
            else "约定样本对照与交付通过"
        )
    )
    return {
        "有效阶段": n,
        "状态": status,
        "下一步": why
        or (
            "补做原版与成品实操，将失败项修复后回到最早变动阶段重测，未实测禁止交付为成功"
            if ui or missing or pending
            else "报告实测范围、排除及未验项"
        ),
        **report,
    }


def validate(files):
    records, why = judge(files)
    state = read(files, s.STATE)["完成"]
    s.require(records == state, "阶段记录已失效，重新执行 next · " + why)
    if len(records) >= 6:
        import audit

        rows = s.parse(files[DATA])
        expected_rows = feature_rows(files, len(records), evidence(files, len(records)))
        s.require(rows == expected_rows, "功能清单不一致，按锁定记录重新生成")
        pending = evidence(files, len(records)).get("异常恢复核对", {}).get("待核", {})
        s.require(not audit.review_cases(files, rows, pending)[1], "回归样本缺失或失效")
        for k, cases in read(files, audit.CASES).items():
            for kind in (*audit.KINDS, "保存重开"):
                if kind == "异常恢复" and k in pending:
                    s.require(cases[kind] == {"待核": pending[k]}, "待核记录不符")
                    continue
                item = (
                    read(files, card(6))["新样本"][k]
                    if kind == "新样本"
                    else read(files, card(2))["功能"][k]["样本"][kind]
                )
                s.require(
                    all(cases[kind][f] == item[f] for f in ("输入", "预期")),
                    "回归与锁定样本不符",
                )
                s.require(cases[kind]["实得"] == item["预期"], "回归实得不符")
    return records


def is_current(files):
    return TARGET in files or (
        s.STATE in files and read(files, s.STATE).get("版本") == 6
    )


def legacy_six(files):
    """Allow an old unbound seventh receipt only as proof for an exact rollback."""
    state = read(files, s.STATE)
    six, reason = judge(files, 6)
    s.require(len(six) == 6 and not reason and not s.held(files), "须有有效前六阶段且未暂停")
    stamp = proof(files, 7, six[-1]["摘要"], _old_seven=True)
    s.require(state["完成"] == six + [dict(阶段=7, 摘要=stamp, 结论="通过")], "旧七阶段记录不符")
    return {**state, "完成": six}


def transition(before, after):
    s.require(TARGET in after, "不能移除目标与执行记录")
    if before.get(TARGET):
        s.require(before[TARGET] == after[TARGET], "目标变化须独立建档核对")
    for n in SCRIPTS:
        if history(n) in before:
            old = read(before, history(n))
            s.require(
                read(after, history(n))[: len(old)] == old, "不能覆盖失败和复测回执"
            )
    a = validate(after)
    if (len(a) == 6 and is_current(before) and s.STATE in before
            and len(read(before, s.STATE)["完成"]) == 7
            and len(judge(before)[0]) == 6):
        s.require(before.keys() == after.keys() and all(k == s.STATE or before[k] == after[k] for k in before)
                  and read(after, s.STATE) == legacy_six(before), "旧交付仅允许退回原六阶段")
        return 6
    b = validate(before) if is_current(before) else []
    # A first delivery may carry a complete local chain. Never waive validation
    # for partial imports, edits to existing history or held projects.
    if not before and len(a) == 7:
        s.require(not s.held(after) and complete(verdict(after)), "首交须完整通过全部程序对照")
        return 7
    s.require(len(a) <= len(b) + 1, "每次只合入一个阶段")
    if len(a) < len(b):
        s.require(a == b[: len(a)], "变更先退回相应阶段")
    else:
        s.require(a[: len(b)] == b, "旧证据已变，先退回重测")
    if len(b) < 4:
        s.require(s.sources(before) == s.sources(after), "技术验证前不能提交源码")
    return len(a)
