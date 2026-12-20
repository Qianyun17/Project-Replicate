"""Trusted controller only. No lookup of an authority, paths or actors from a project."""
import independent as review
from stage import digest


def receive(files, journal, lock_id, *, authority, received_at, decision):
    """Return an extended copy. Caller authenticates authority and raw files, serializes
    writers, checks revocation and commits against the same head, never a project claim.
    """
    require = review.require
    require(isinstance(journal, list) and isinstance(lock_id, str) and lock_id.isascii()
            and lock_id.replace('-', '').isalnum(), '未识别委托')
    prior, = [e for e in journal if e['kind'] == 'lock' and e['id'] == lock_id]
    require(prior.get('authority') == authority and isinstance(authority, dict)
            and all(isinstance(authority.get(k), str) and authority[k].strip()
                    for k in ('installation','method','dispatch','reviewer','operator')),
            '请核原生委托和安装')
    key, case = prior['feature'], prior['case']
    row = review.independent_progress(files, journal).get(key, {})
    require(row.get('在办', {}).get(case) == lock_id, '非当前在办，先查历史，不重复收件')
    require(type(received_at) is int and received_at >= journal[-1]['time'], '收件时间不符')
    roles = ['original','review'] if decision == '不适用' else ['original','execution','review']
    event = dict(kind='review', id='received-'+lock_id, time=received_at, lock_id=lock_id,
                 operator=authority['operator'], reviewer=authority['reviewer'],
                 decision=decision, hashes={})
    for name in roles:
        path = '00 项目管理/本机独验/' + name + '/' + lock_id + '.json'
        require(path in files, name + ' 原件待核，保留原委托')
        event[name] = path
        event['hashes'][path] = review.sha(files[path])
    review.assess(files, event, prior)
    updated = journal + [event]
    result = review.independent_progress(files, updated)[key]
    require(result['当前'].get(case, {}).get('裁决') == event['id'], '收件冲突，查原账')
    return updated


def reader_for(context, journal, *, authorized_head):
    """One trusted call. A new process has to establish its own authority."""
    require = review.require
    expected = digest(context)
    def read(current):
        require(digest(current) == expected and digest(context) == expected, '项目或安装有变化')
        require(authorized_head() == digest(journal), '委托撤回或账本发生变化')
        return dict(context=current, events=journal)
    return read


def installation_id():
    """At the trusted installation, pin this value outside the project before delegation."""
    from pathlib import Path
    import project
    root = Path.cwd()
    stat = root.stat()
    path = Path('.local/rae-setup.json')
    project.safe(path)
    return digest([str(root), stat.st_dev, stat.st_ino, review.sha(path.read_bytes())])


def status_reader(binding, journal, *, current_grant):
    """Only a trusted host supplies a current grant from independently held records.

    Here binding is the Batch.reader scope (installation, context, raw_target,
    no_trigger), not dispatch.inspect output. For head = digest(journal),
    current_grant() must independently confirm digest([binding, head]) each time.
    Never derive authorization from project input or refresh it on drift.
    Invoke through rae.main(read_custody=...) in the verified installation.
    """
    require = review.require
    pinned = digest([binding, digest(journal)])
    def read(context):
        require(current_grant() == pinned == digest([binding, digest(journal)]),
                '先核原生委托、范围和最新账头')
        require(binding['installation'] == installation_id() and
                binding['context'] == context, '项目或安装已变')
        for event in journal:
            if event['kind'] == 'lock':
                auth = event['authority']
                require(auth['installation'] == binding['installation']
                        and auth['method'] == context['method']
                        and event['lock']['project'] == binding['raw_target'],
                        '原锁来自其他安装或目标')
        return dict(context=context, events=journal, scope=binding)
    return read


def applicable(files, report, binding):
    """Separate, one-call CLI scope. Do not alter the program verdict."""
    import intake
    import verified as v
    if (not binding or report['有效阶段'] != 7 or report.get('停撤待核')
            or report.get('独核记录状态') != '本轮已读取'
            or intake.withdrawal(files) or v.kind(files) != '命令行'
            or v.target(files).get('恢复核验') != 3 or not v.target(files).get('逐例依据')
            or binding['raw_target'] != review.sha(files[v.TARGET])
            or binding['context']['snapshot'] != digest(files)):
        return
    detail = report['异常恢复核对']
    missing = set(detail['待核'])
    if (not missing or v.gaps(files) or report['范围待核'] or report['界面未覆盖']
            or detail['业务待核'] or detail['省略恢复仍未区分']
            or set(report['原版未覆盖']) != missing
            or v.read(files, v.card(7)).get('依据等级') != '实测'):
        return
    features = v.read(files, v.card(2))['功能']
    samples = v.read(files, v.card(6))['新样本']
    rows = report['逐项独审']
    confirmed = binding.get('no_trigger', {})
    if not features or set(features) != set(rows) or set(features) != set(samples) or set(confirmed) != missing:
        return
    for key, feature in features.items():
        current = rows[key]['当前']
        if set(current) != set(review.CASES):
            return
        for action in review.CASES:
            record = current[action]
            if action == '异常恢复' and key in missing:
                if record['判定'] != '不适用' or confirmed[key] != record['裁决']:
                    return
                continue
            case = samples[key] if action == '新样本' else feature['样本'][action]
            if case.get('依据等级') != '实测' or record['判定'] != '实测':
                return
    return dict(结论='本轮命令行适用动作已验收', 功能数=len(features),
                同实例恢复不适用=sorted(missing), 限制='只限中控逐项核实的本次交付，不替代整体验收')
