"""Custodian-only historical comparison. No shell, transcript or attachment reads."""
import re
import time
from collections import Counter
from copy import deepcopy

import intake
from stage import digest, require


def _sha(value):
    return type(value) is str and bool(re.fullmatch('[0-9a-f]{64}', value))


def _window(value):
    return (type(value) is list and len(value) == 2
            and all(type(t) is int for t in value) and 0 < value[0] <= value[1])


def _order(row, stamp, field):
    end, event = row.get('ended'), row.get(field)
    if (row.get('same_clock') is not True or type(stamp) is not int
            or not _window(end) or not _window(event) or stamp <= end[1]
            or event[0] <= end[1]):
        return '未知'
    if stamp < event[0]:
        return '之前'
    return '之后' if stamp > event[1] else '未知'


def _check(packet, binding, head):
    require(packet['binding'] == binding and packet['head'] == head
            and packet['withdrawn'] is False and _sha(packet['mandate'])
            and type(packet['not_before']) is int and type(packet['expires']) is int
            and 0 < packet['not_before'] <= time.time() < packet['expires'], '范围待核')
    scope = packet['scope']
    require(type(scope) is list and scope and type(packet['commands']) is list
            and all(type(k) is list and len(k) == 4
                    and all(type(x) is str and x.strip() for x in k) for k in scope)
            and len(set(map(tuple, scope))) == len(scope)
            and scope == [r['key'] for r in packet['commands']], '子项待核')


def _compare(packet, history):
    revisions, tags, latest = {}, {}, {}
    for h in history:
        issue = h['id']
        require(re.fullmatch('I-[0-9a-f]{12}', issue), '编号待核')
        revisions[issue, h['revision']] = h
        latest[issue] = h['revision']
        for field in ('detail', 'note'):
            for line in h[field].splitlines():
                if line.startswith('RAE失败记录 辅助 '):
                    tags.setdefault(line, set()).add(issue)

    rows = packet['commands']
    uses = Counter()
    for r in rows:
        uses.update({(path, sha) for _, _, path, sha in r['refs']})
    results = []
    for n, row in enumerate(rows, 1):
        marker = 'RAE失败记录 辅助 ' + digest([packet['binding'], packet['mandate'],
                                         row['key'], row['source']])
        kind = row['kind']
        code = row['code']
        if not (row['visible'] is True and _sha(row['source']) and _sha(row['basis'])
                and row['basis'] != row['source'] and kind in ('正常', '失败')):
            kind = '待核'
        candidates = tags.get(marker, set()).copy()
        result = dict(序号=n, 定位=marker, 受托判断=kind,
                      外层退出=('未知' if type(code) is not int else '非零' if code else '零'),
                      登记='待核')
        results.append(result)
        matches = []
        for issue, rev, path, sha in row['refs']:
            h = revisions.get((issue, rev))
            if h and type(rev) is int:
                candidates.add(issue)
                if (_sha(sha) and uses[path, sha] == 1
                        and h['evidence'].get(path) == sha):
                    matches.append(h)
        result['候选'] = sorted(candidates)
        if kind == '正常' and not candidates and not row['refs']:
            result['登记'] = '不据退出码报错'
        if (kind == '失败' and matches and len(candidates) == 1
                and len(matches) == len(row['refs']) == len(set(map(tuple, row['refs'])))):
            first = min(matches, key=lambda h: h['revision'])
            result.update(登记='有据对应', 首次匹配=first['revision'], 最新修订=latest[first['id']],
                          相对修复=_order(row, first['time'], 'fix'),
                          相对回合结束=_order(row, first['time'], 'turn_end'))
    return results


def review(root, binding, head, read):
    """Called only via controller.run(status, command_read=read), outside writer locks.

    The host checks the installation, native assignment, results and individual
    evidence links independently. read() returns binding, head, mandate (native
    assignment digest), not_before/expires (Unix seconds), withdrawn, ordered
    scope of [thread, turn, command, part] keys and matching commands.
    Each command supplies key, source (receipt SHA256), code (outer or None),
    visible (actual part result known), kind (正常/失败/待核), basis (separate
    assessment SHA256 or None), refs = [[issue, revision, path, evidence SHA256]].
    Include each verified revision link once, even when evidence is retained. Optional ended, fix and turn_end are
    closed ns intervals including measurement error on the issue clock. Only set
    same_clock=True if the common clock and error bounds were verified.
    """
    try:
        packet = deepcopy(read())
        _check(packet, binding, head)
        history = intake.issue_history(root, binding['project'])
        rows = _compare(packet, history)
        require(digest(packet) == digest(read())
                and digest(history) == digest(intake.issue_history(root, binding['project'])),
                '核对期间变化')
        _check(packet, binding, head)
        return dict(依据=digest([packet, history]), 逐项=rows,
                    限制='仅列明子项及已核对应，首次匹配不证明处理完成或其余无遗漏')
    except Exception:
        # Failure of this optional host callback must not replace the status.
        return dict(状态='待核')
