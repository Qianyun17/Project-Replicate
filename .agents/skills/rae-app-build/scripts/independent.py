"""Project evidence projection using an ordered journal supplied by trusted custody.

The caller authenticates native participants, delegations, chronology, file provenance
and complete journal heads. Project files cannot provide the journal.
"""
import hashlib
import json
from pathlib import PurePosixPath

import stage
import argv_edges
from project import unique

BASE = "00 项目管理/执行/"
CASES = ("正常", "保存重开", "新样本", "异常恢复")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(files, path):
    return json.loads(files[path], object_pairs_hook=unique)


def sha(value):
    if isinstance(value, str):
        value = value.encode()
    return hashlib.sha256(value).hexdigest()


def implementation_paths(task, design, key):
    text = design.get("实现位置")
    if "实现位置核验" not in task:
        return [text]
    version = task["实现位置核验"]
    require(type(version) is int and version == 1, "未知实现位置核验版本")
    paths = text.splitlines() if isinstance(text, str) else []
    hint = key + " 实现位置须逐行填写 04 程序源码/ 下的项目相对文件路径，说明另填规划说明"
    require(paths and len(paths) == len(set(paths)), hint)
    for path in paths:
        require(path.startswith(stage.CODE) and path != stage.CODE + "README.md"
                and all(part not in ("", ".", "..") for part in path.split("/"))
                and not any(c in path for c in '\\:*?"<>|')
                and not any(ord(c) < 32 for c in path), hint)
    return paths


def independent_lock(files, key, dependency_paths, input_text, expected_text, case):
    feature = load(files, BASE + "2.json")["功能"][key]
    role = load(files, BASE + "1.json")["入口"][feature["入口"]]
    design = load(files, BASE + "3.json")["方案"][key]
    paths = sorted(set(dependency_paths))
    implementation = implementation_paths(load(files, BASE + "目标.json"), design, key)
    require(case in CASES and paths and set(implementation).issubset(paths), "须锁定功能实现及依赖")
    require(all(path in files for path in paths), key + " 缺实际文件，先核设计路径及依赖")
    require(all(PurePosixPath(p).as_posix() == p and not PurePosixPath(p).is_absolute()
                and ".." not in PurePosixPath(p).parts for p in paths), "依赖路径无效")
    require(isinstance(input_text, str) and isinstance(expected_text, str) and expected_text, "输入及预期未锁定")
    if case == "新样本":
        require(input_text not in [r["输入"] for r in feature["样本"].values()], "新样与开发样本相同")
    return dict(project=sha(files[BASE + "目标.json"]), feature=key, case=case,
                scope=stage.digest([role, feature, design]), dependencies={p: sha(files[p]) for p in paths},
                input=input_text, expected=expected_text)


def group_lock(files, key, dependencies, case, group, stamp):
    require(case == "新样本" and load(files, BASE + "1.json").get("产品形态") == "命令行",
            "仅支持已核纯参数命令行新样本")
    samples = load(files, BASE + "2.json")["功能"][key]["样本"]
    inputs, expected = argv_edges.material(samples, group, stamp)
    lock = independent_lock(files, key, dependencies, inputs, expected, case)
    return dict(lock, argv_group=group)


def assess(files, event, prior):
    lock = prior["lock"]
    key, case = prior["feature"], prior["case"]
    grouped = "argv_group" in lock
    if grouped:
        current = group_lock(files, key, lock["dependencies"], case, lock["argv_group"], prior["time"])
    else:
        current = independent_lock(files, key, lock["dependencies"], lock["input"], lock["expected"], case)
    require(lock == current, "当前依赖或范围已变")
    if 'trial_digest' in prior or 'trial_basis' in prior:
        import feature_trial
        require(prior['trial_digest'] and prior['trial_basis'] == feature_trial.basis(files, key),
                '分项预检的程序、驱动或前置阶段变化')
    instances = []
    if 'neutral' in prior:
        import neutral
        neutral.declaration(files, lock, prior['neutral'])
    original_trace = []
    operator, reviewer = event["operator"], event["reviewer"]
    require(operator and reviewer and operator != reviewer and reviewer == prior["reviewer"], "身份或委托不符")
    decision = event["decision"]
    require(decision == "实测" or (decision == "不适用" and case == "异常恢复"), "裁定不适用")
    names = ["original", "execution", "review"] if decision == "实测" else ["original", "review"]
    paths = [event[n] for n in names]
    require(len(set(paths)) == len(names) and set(paths) == set(event["hashes"]), "原件范围不符")
    binding = stage.digest(prior)
    observations = {}
    for name, path in zip(names, paths):
        require(sha(files[path]) == event["hashes"][path], "原件字节已变")
        data = load(files, path)
        require(data["binding"] == binding and data["role"] == name, "原件关联不同")
        if name == "review":
            require(data["decision"] == decision and data["observations"] == observations
                    and data["reason"].strip() and data["actor"] == reviewer, "独审未对应实件")
        else:
            require(data["actor"] == (operator if name == "execution" else reviewer), "原件执行身份不同")
            require(all(type(t) is int for t in [data["started"], data["ended"]])
                    and prior["time"] < data["started"] <= data["ended"] <= event["time"], "运行时点不符")
            if 'neutral' in prior:
                instances.extend(neutral.check(prior['neutral'], name, data))
                require(len(set(instances)) == len(instances), '保持不变的原版、成品及省略场次重复')
            if grouped:
                argv_edges.verify(lock, data)
                if name == "original":
                    original_trace = data["trace"]
                else:
                    argv_edges.separate(original_trace, data["trace"])
            if decision == "实测":
                require(data["input"] == lock["input"] and data["observed"] == lock["expected"]
                        and data["trace"], "输入、实得或操作记录缺失")
            else:
                require(data["scope_basis"].strip(), "无原版适用范围依据")
            observations[name] = sha(files[path])
    return decision


def independent_progress(files, custody=None):
    features = load(files, BASE + "2.json")["功能"] if BASE + "2.json" in files else {}
    rows = {key: {"当前": {}, "历史": [], "在办": {}, "待复核": {}, "状态": "待独审"} for key in features}
    locks, withdrawn, ids = {}, set(), set()
    latest = {}
    previous = -1
    try:
        for event in custody or ():
            eid, stamp, kind = event["id"], event["time"], event["kind"]
            require(isinstance(eid, str) and eid and eid not in ids and type(stamp) is int and stamp >= previous,
                    "保管事件顺序或编号不符")
            ids.add(eid)
            previous = stamp
            if kind == "lock":
                key, case = event["feature"], event["case"]
                require(case in CASES and isinstance(key, str) and event["reviewer"], "委托范围不符")
                locks[eid] = event
                if key not in rows:
                    continue
                latest[key, case] = eid
                rows[key]["待复核"].pop(case, None)
                rows[key]["在办"][case] = eid
                rows[key]["当前"].pop(case, None)
                continue
            prior = locks[event["lock_id"]]
            key, case = prior["feature"], prior["case"]
            if kind == "withdraw":
                withdrawn.add(event["lock_id"])
            else:
                require(kind == "review", "未知保管事件")
            if key not in rows:
                continue
            row = rows[key]
            if latest[key, case] != prior["id"]:
                state = "旧锁撤回" if kind == "withdraw" else "旧锁迟交，仅历史"
                row["历史"].append({"事件": eid, "动作": case, "结果": state})
                continue
            row["在办"].pop(case, None)
            if kind == "withdraw":
                if row["当前"].get(case, {}).get("锁") == prior["id"]:
                    row["当前"].pop(case)
                state = "已撤回"
                row["待复核"][case] = dict(锁=prior["id"], 事件=eid, 原因=state,
                                           撤回说明=event.get("reason") or "原记录未注明，核原委托")
            elif prior["id"] in withdrawn:
                state = "已撤回，迟交仅历史"
            else:
                try:
                    state = assess(files, event, prior)
                    row["待复核"].pop(case, None)
                    row["当前"][case] = {"判定": state, "锁": prior["id"], "裁决": eid}
                except (KeyError, TypeError, AttributeError, ValueError) as error:
                    row["当前"].pop(case, None)
                    state = "待核 " + str(error)
                    row["待复核"][case] = dict(锁=prior["id"], 事件=eid, 原因=state)
            row["历史"].append({"事件": eid, "动作": case, "结果": state})
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        for row in rows.values():
            row["当前"].clear()
            row["在办"].clear()
            row["待复核"].clear()
            row["状态"] = "保管链待核 " + str(error)
        return rows
    for row in rows.values():
        if set(row["当前"]) == set(CASES):
            row["状态"] = "适用动作已独核"
        elif row["当前"]:
            row["状态"] = "部分已独核"
    return rows
