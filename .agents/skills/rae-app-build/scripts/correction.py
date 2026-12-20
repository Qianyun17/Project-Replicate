"""In-memory source correction preview only. No writer, CLI or replacement grants."""
import json
import re
import intake
import stage as s
import verified as v


def preview(files, observations, *, current_grant):
    """The custodian independently checks native authority, original, review,
    board holds and in-flight work. No grant or evidence from project fields.
    """
    before = s.digest(files)
    pin = s.digest([before, observations])
    s.require(current_grant() == pin, "未核当次原始依据与独审")
    s.require(not s.held(files) and not intake.withdrawal(files), "先核停撤")
    s.require(len(v.validate(files)) == 2 and v.kind(files) == "网页"
              and v.target(files).get("恢复核验") == 3 and v.target(files).get("补证锁") == 1,
              "只预览同版网页第二阶段")
    allowed = {v.TARGET, v.card(1), v.card(2), v.card(3), v.review(1), v.review(2)}
    s.require(not s.sources(files) and not any(
        (path.startswith(v.BASE) and path not in allowed)
        or path.startswith(v.PACKAGE) or path in v.SCRIPTS.values() for path in files),
        "已有下游材料，另核影响范围")
    if v.card(3) in files:
        s.require(s.digest(v.read(files, v.card(3))) == s.digest(v.template(3, files)), "已有设计")
    one, two = [v.read(files, v.card(n)) for n in (1, 2)]
    s.require(isinstance(observations, dict) and observations, "缺逐项原版依据")
    changes = {}
    for key, proof in observations.items():
        feature = two["功能"][key]
        ref = feature["入口"]
        entry = one["入口"][ref]
        normal = feature["样本"]["正常"]
        recovery = feature["样本"]["异常恢复"]
        backward = two["倒查"][key]
        s.require(proof["feature"] == key and proof["entry"] == ref and proof["event"] == "load"
                  and recovery["动作事件"] in ("input", "hashchange")
                  and recovery["依据等级"] == "实测" and feature["证据等级"] == "实测"
                  and normal["依据等级"] == "实测", "动作及原始依据不符")
        raw = proof["readings"]
        obj = recovery["观察对象"]
        s.require(isinstance(raw, list) and len(raw) == 3
                  and s.digest(raw) == s.digest(recovery["原版读回"]), "原版读回不符")
        previous = recovery["预期"]
        actual = raw[-1][obj]
        s.require(isinstance(previous, str) and isinstance(actual, str), "仅允许字符串")
        if previous != actual:
            s.require(actual == json.dumps(previous, ensure_ascii=False)
                      and json.loads(actual) == previous, "原始值不可单层还原")
            s.require(sum(r["入口"] == ref for r in two["功能"].values()) == 1, "入口共用待核")
            for row, field in ((entry, "预期"), (feature, "输出"), (normal, "预期"),
                               (recovery, "预期"), (backward, "结果")):
                s.require(row[field] == previous, "五处原值不一致")
                row[field] = actual
        changes[key] = dict(原事件=recovery["动作事件"], 新事件="load", 表示变化=previous != actual,
                            原件摘要=s.digest(proof))
        recovery["动作事件"] = "load"
    candidate = files.copy()
    for n, data in enumerate((one, two), 1):
        candidate[v.card(n)] = json.dumps(data, ensure_ascii=False, indent=2)
    expected = v.expected({**candidate, v.card(5): json.dumps(v.template(5, candidate))}, 5)
    for key in changes:
        row = expected[key]["异常恢复"]
        s.require(s.digest([row[k] for k in ("前置", "触发后", "恢复后")])
                  == s.digest(observations[key]["readings"]), "重算不符")
    del candidate[v.review(2)]
    prior = ""
    for n in (1, 2):
        prior = v.material(candidate, n, prior)
        candidate[v.review(n)] = json.dumps(v.approval(candidate, n, prior), ensure_ascii=False)
    records, _ = v.judge(candidate)
    candidate[s.STATE] = json.dumps(dict(版本=6, 完成=records), ensure_ascii=False)
    s.require(len(v.validate(candidate)) == 2, "复算未到第二阶段")
    s.require(current_grant() == pin == s.digest([s.digest(files), observations]), "期间发生变化")
    return dict(范围="仅内存预览，原锁不变，不授权推进", 前像=before, 变动=changes, 拟审摘要=prior)


def exit_pairs(files):
    """Identify a conflicting recovery declaration, not a finding of non-applicability."""
    if v.kind(files) != '命令行':
        return {}
    pairs = {}
    for key, feature in v.read(files, v.card(2))['功能'].items():
        sample = feature['样本']['异常恢复']
        event = sample.get('动作事件')
        if sample.get('依据等级') != '实测' or not isinstance(event, str) or event.strip() != 'process_exit':
            continue
        try:
            args = json.loads(sample['输入'])
            result = json.loads(sample.get('触发后', ''))
        except (TypeError, ValueError):
            continue
        if (isinstance(args, list) and all(isinstance(a, str) for a in args)
                and isinstance(result, list) and len(result) == 3
                and all(isinstance(x, str) for x in result[:2])
                and type(result[2]) is int and result[2] != 0):
            pairs[key] = (args, result)
    return pairs


def _check_exit_evidence(files, features, observations):
    pairs = exit_pairs(files)
    s.require(set(pairs) == set(observations), '须逐项核实本次所有异常退出')
    pids, traces = set(), set()
    for key, (args, _) in pairs.items():
        sample = features[key]['样本']['异常恢复']
        group = {k for k, (argv, _) in pairs.items() if argv == args}
        s.require(set(sample.get('共用', [])) == (group if len(group) > 1 else set()),
                  '同一参数的共用范围不符')
        proof = observations[key]
        s.require(proof.get('files') == {} and proof.get('stdin') == ''
                  and proof.get('event') == sample['动作事件']
                  and proof.get('pid') not in pids and proof.get('trace_sha256') not in traces,
                  '须核无文件、未写入标准输入及逐项独立进程和原件')
        pids.add(proof['pid'])
        traces.add(proof['trace_sha256'])
        s.require(sample.get('原版读回') == [{sample['观察对象']: sample[field]}
                  for field in ('前置', '触发后', '预期')], '三段原版读回与旧卡不符')
    return pairs


def cli_successor(files, observations, *, current_grant, argv_only=False):
    """Return three draft files only. Host retains the frozen source, approvals and
    failed runs, verifies native actors, original identity and full raw traces, and
    supplies a one-task grant. Never install this draft over an existing project.
    """
    before = s.digest(files)
    s.require(type(argv_only) is bool, '须明确输入格式')

    def binding(snapshot):
        return s.digest((['cli-exit-argv-v1'] if argv_only else []) + [snapshot, observations])

    pin = binding(before)
    s.require(current_grant() == pin, '须核本次纠错授权和独立原版实测')
    s.require(not s.held(files) and not intake.withdrawal(files), '先核停撤')
    records = v.validate(files)
    task = v.target(files)
    s.require(len(records) == 4 and v.kind(files) == '命令行'
              and task.get('恢复核验') == 3 and task.get('补证锁') == 1
              and task.get('逐项核验') == 1 and v.history(6) not in files
              and v.history(7) not in files, '仅限命令行有效四阶段、第五阶段失败')
    runs = v.read(files, v.history(5))
    s.require(isinstance(runs, list) and runs, '缺原第五阶段失败记录')
    previous = ''
    for run in runs:
        s.require(run['复测自'] == previous and run['通过'] is False, '原失败链不符')
        if previous:
            v.strings(run, ['修复'])
            s.require(run.get('执行依据') and run['执行依据'] != prior_basis, '执行依据未变')
        prior_basis = run.get('执行依据')
        previous = s.digest(run)
    last = runs[-1]
    s.require(last['版本'] == v.material(files, 5, records[-1]['摘要'])
              and re.fullmatch('[0-9a-f]{64}', last['日志摘要'])
              and type(last['退出码']) is int and last['退出码'] == 0 and last['撤除成品'] == '不能通过'
              and last['样本锁'] == v.check_samples(files, 5, runs), '原第五阶段现场不符')
    two = v.read(files, v.card(2))
    expected = v.expected(files, 5)
    s.require(isinstance(observations, dict) and observations and set(observations) <= set(expected),
              '缺独立触发依据或多余功能')
    pairs = _check_exit_evidence(files, two['功能'], observations) if argv_only else {}
    changes = {}
    for key, proof in observations.items():
        feature = two['功能'][key]
        sample = feature['样本']['异常恢复']
        if argv_only:
            trigger, after = pairs[key]
        else:
            trigger = json.loads(sample['输入'], object_pairs_hook=v.unique)
            after = json.loads(sample['触发后'])
            s.require(isinstance(trigger, list) and len(trigger) == 3 and isinstance(trigger[0], list)
                      and all(isinstance(a, str) for a in trigger[0]) and isinstance(trigger[1], dict)
                      and isinstance(trigger[2], str) and isinstance(after, list) and len(after) == 3
                      and type(after[0]) is int and after[0] != 0 and all(isinstance(x, str) for x in after[1:]),
                      '缺命令行三要素或异常退出读数')
        s.require(proof['feature'] == key and proof['entry'] == feature['入口']
                  and proof['version'] == feature['原版版本'] and proof['source'] == feature['来源']
                  and proof['event'] == sample['动作事件'] and sample['依据等级'] == '实测'
                  and s.digest(proof['input']) == s.digest(trigger)
                  and s.digest(proof['result']) == s.digest(after), '入口、版本、触发或读数不同')
        s.require(proof['stdin_open'] is True and proof['self_exit'] is True
                  and all(type(proof[n]) is int and proof[n] > 0 for n in ('pid','start_ns','end_ns'))
                  and proof['start_ns'] < proof['end_ns']
                  and re.fullmatch('[0-9a-f]{64}', proof['trace_sha256']), '须核未关管道自行退出原件')
        group = sample.get('共用', [])
        s.require(set(group) <= set(observations), '共用触发须逐项核实')
        changes[key] = dict(原样本摘要=s.digest(sample), 原件摘要=proof['trace_sha256'])
        del expected[key]['异常恢复']
        feature['样本']['异常恢复'] = dict(输入='待核', 预期='待核', 依据等级='待核',
            依据='原版触发后进程已退出，另启进程不算恢复。旧样本摘要 ' + changes[key]['原样本摘要']
               + '，独立原版记录摘要 ' + proof['trace_sha256'],
            恢复条件='仅在原版存在同实例恢复路径时另核前置、触发、纠正及省略对照')
    s.require(s.digest(expected) == s.digest(last['实得']), '另有功能差异，不能按仅缺恢复纠错')
    draft = {v.TARGET: files[v.TARGET], v.card(1): files[v.card(1)],
             v.card(2): json.dumps(two, ensure_ascii=False, indent=2) + '\n'}
    first = v.material(draft, 1, '')
    s.require(first == records[0]['摘要'], '首卡不一致')
    stamp = v.material(draft, 2, first)
    old = v.sample_lock(files, 5)
    new = v.sample_lock(draft, 5)
    s.require(old.keys() == new.keys() and all(old[k]['基础'] == new[k]['基础'] for k in old)
              and all('恢复' in old[k] and '恢复' not in new[k] for k in changes), '基础锁或纠错范围不符')
    s.require(current_grant() == pin == binding(s.digest(files)), '期间发生变化')
    return dict(草稿=draft, 前像=before, 变动=changes, 拟审摘要=stamp,
                范围='仅新隔离安装同目标草稿。保留原件与旧失败，重新核一至七阶段，恢复仍待核。')
