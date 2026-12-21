"""Optional, explicitly run development check. No stage writes or role grants."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import independent
import project
import stage as s
import verified as v


def basis(files, key):
    records, _ = v.judge(files, 4)
    task = v.target(files)
    s.require(len(records) == 4 and v.kind(files) == '命令行' and task.get('恢复核验') == 3
              and task.get('实现位置核验') == 1, '仅限当前格式、第四阶段通过的命令行项目')
    design = v.read(files, v.card(3))['方案']
    s.require(key in design, '未登记该项')
    paths = independent.implementation_paths(task, design[key], key)
    entry = paths[0]
    for other, row in design.items():
        if other != key:
            s.require(entry not in independent.implementation_paths(task, row, other),
                      '首行须为该功能可独立撤除的实现，不能撤共用文件')
    s.require(all(files.get(p, '').strip() for p in paths), '实现或依赖未齐')
    return dict(feature=key, fourth=records[-1]['摘要'], entry=entry,
                dependencies={p: independent.sha(files[p]) for p in paths},
                card=independent.sha(files[v.card(5)]), driver=independent.sha(files[v.SCRIPTS[5]]))


def ready(files, key):
    info = basis(files, key)
    previous = v.history(5)
    runs = v.read(files, previous) if previous in files else []
    stamp = v.material(files, 5, info['fourth'])
    if previous in files:
        v.checked_run_stamp(files, 5, info['fourth'], stamp, runs)
    s.require(len(v.judge(files)[0]) == 4, '整批第五已通过，沿用原逐项派收')
    return info


def validate(files, key, trial, binding):
    info = ready(files, key)
    s.require(trial['binding'] == binding and trial['basis'] == info
              and trial['history'] == s.digest(files.get(v.history(5))), '单项预检现场变化')
    expected = v.expected(files, 5)[key]
    results = trial['runs']
    arms = ['正常', '撤实现'] + (['省略恢复'] if '异常恢复' in expected else [])
    s.require(set(results) == set(arms), '单项对照不全')
    last = 0
    for arm in arms:
        row = results[arm]
        s.require(type(row['code']) is int and row['code'] == 0 and set(row['output']) == {key}
                  and type(row['started']) is int and type(row['ended']) is int
                  and last < row['started'] <= row['ended'] <= time.time_ns(), '预检退出、编号或时点待核')
        for stream in ('stdout', 'stderr'):
            value = row.get(stream)
            s.require(isinstance(value, str) and len(value) == 64 and
                      all(c in '0123456789abcdef' for c in value), '预检双流摘要缺失')
        last = row['ended']
    s.require(results['正常']['output'][key] == expected, '单项实得与开发样本不符')
    s.require(results['撤实现']['output'][key] == {'不可用': '目标实现缺失'}, '仅撤目标实现后未明确不可用')
    if '异常恢复' in expected:
        s.require(v.omission_matches(expected, results['省略恢复']['output'][key]), '省略恢复未区分')
    return info


def execute(files, key, binding):
    info = ready(files, key)
    path = v.SCRIPTS[5]
    results = {}
    arms = ['正常', '撤实现']
    if '异常恢复' in v.expected(files, 5)[key]:
        arms.append('省略恢复')
    for arm in arms:
        with tempfile.TemporaryDirectory(prefix='rae-feature-') as tmp:
            for rel in [path, *info['dependencies']]:
                if arm == '撤实现' and rel == info['entry']:
                    continue
                dest = Path(tmp) / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open('xb') as f:
                    f.write(s.raw(files[rel]))
            env = dict(os.environ, RAE_FEATURE=key, RAE_SKIP_RECOVERY='1' if arm == '省略恢复' else '0')
            start = time.time_ns()
            try:
                r = subprocess.run([sys.executable, '-B', '-X', 'utf8', path], cwd=tmp,
                                   env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            except subprocess.TimeoutExpired as error:
                raise ValueError(arm + '超时') from error
            end = time.time_ns()
            s.require(r.returncode == 0, arm + '执行失败，不能按撤除通过')
            actual = json.loads(r.stdout, object_pairs_hook=project.unique)
            s.require(isinstance(actual, dict) and set(actual) == {key}, arm + '须只返回当前功能')
            results[arm] = dict(started=start, ended=end, code=r.returncode, output=actual,
                                stdout=independent.sha(r.stdout), stderr=independent.sha(r.stderr))
    trial = dict(binding=binding, basis=info, history=s.digest(files.get(v.history(5))), runs=results)
    validate(files, key, trial, binding)
    return trial


def _local_routes(files, features, records):
    """Route by declared files only. The actual trial still has to run."""
    import coordination
    import rae

    task = v.target(files)
    if len(records) >= 5 or v.kind(files) != '命令行' or task.get('恢复核验') != 3:
        return dict.fromkeys(features, '整批')
    design = v.read(files, v.card(3))['方案']
    paths = {k: independent.implementation_paths(task, design[k], k) for k in features}
    shared = rae.entry_references(task, design)
    graph = coordination.dependencies({k: {'依赖': row.get('依赖', '无')} for k, row in features.items()})
    route = {}
    for key, fileset in paths.items():
        if key in shared:
            route[key] = '整批'
            continue
        pending = set(graph[key])
        seen = set()
        while pending:
            dep = pending.pop()
            seen.add(dep)
            pending.update(set(graph[dep]) - seen)
        if (any(not files.get(p, '').strip() for p in fileset)
                or any(not set(paths[d]).issubset(fileset) for d in seen)):
            route[key] = '待依赖'
        else:
            route[key] = '可独立预检'

    # Check common stage prerequisites once, even for a large design.
    try:
        prior = records[-1]['摘要']
        v.material(files, 5, prior)
        if v.history(5) in files:
            runs = v.read(files, v.history(5))
            last = runs[-1]
            s.require(v.consecutive_failures(files, 5, prior, runs) > 0
                      and last['执行依据'] == rae.execution_basis(files, 5, {}, rae.run_sources(files))
                      and last['样本锁'] == v.sample_lock(files, 5)
                      and last['退出码'] == 0 and last['撤除成品'] == '不能通过',
                      '第五失败依据待核')
            got, expected = last['实得'], v.expected(files, 5)
            s.require(got.keys() == expected.keys(), '第五实得不全')
            different = {k for k in expected if got[k] != expected[k]}
            s.require(different, '未定位到逐项差异')
            route.update(dict.fromkeys(different, '失败退修'))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return {k: '待核' if r == '可独立预检' else r for k, r in route.items()}
    return route


def routes(files, report):
    """Project the current handoff. Never infer dispatch from a lock or a missing journal."""
    import intake

    if (report.get('有效阶段', 0) < 4 or report.get('停撤待核') or s.held(files)
            or intake.withdrawal(files) or v.target(files).get('实现位置核验') != 1):
        return {}
    try:
        records = v.validate(files)
        features = v.read(files, v.card(2))['功能']
        rows = report['逐项独审']
        s.require(len(records) == report['有效阶段'] and features.keys() == rows.keys(), '快照待核')
        local = _local_routes(files, features, records)
        known = report['独核记录状态'] in ('未登记', '本轮已读取')
        items = {}
        for key, row in rows.items():
            actions = {}
            for case in independent.CASES:
                if not known:
                    status = '待核'
                elif case in row['待复核']:
                    status = '待复核'
                elif case in row['在办']:
                    status = '在办，已锁待核发送'
                elif case in row['当前']:
                    status = '已验' if row['当前'][case]['判定'] == '实测' else '已核不适用范围'
                else:
                    status = '未登记'
                actions[case] = status
            items[key] = dict(本地=local[key], 独核=actions)
        return dict(逐项=items,
                    接续='先核授权、停撤、原委托与在办。待核查第五入口、驱动及末轮依据，失败沿原号退修。'
                         '整批沿原阶段推进。可独立预检仅指可审驱动后 run --feature，未过第五须受托复核当前预检。'
                         '受托主控用 controller.run 的 status 查原账及原生派收，冲突、未明或在办不重派。'
                         '仅核准缺项按原流程 prepare。已验限本动作，不代替全量回归。')
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return dict(待核='先核当前阶段、功能依赖与保管链，不据此派单。')
