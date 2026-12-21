"""Host-only adapter. Never expose this callback or the external journal to project input."""
import time
from contextlib import closing
from copy import deepcopy
from pathlib import Path

import dispatch
import native_link
import stage as s
from verified_return import identity, pending


COMMON = {'binding','directory','identity','head','action','not_before','expires','withdrawn','data'}
FIELDS = {
    'create': set(),
    'prepare': {'actors','plans'},
    'packet': {'actors','ordered_ids','trials','state','blind_checked'},
    'collect': {'actors','directory','decisions','manifests'},
    'status': {'grant','no_trigger'},
}


def _identity(directory, creating):
    root = Path.cwd()
    s.require(directory.is_absolute() and directory.resolve(strict=True) == directory
              and not directory.is_relative_to(root) and not root.is_relative_to(directory),
              '须独立保管目录')
    pins = [list(identity(directory, folder=True)[:2])]
    if not creating:
        pins.append(list(identity(directory/'events.sqlite3')[:2]))
    s.require(all(pin[1] for pin in pins), '无法核实保管位置')
    return pins


def run(rae, action, *, trusted_read, command_read=None):
    """One host-confirmed operation. On *any* uncertain response inspect the original ledger first."""
    require = s.require
    require(command_read is None or action == 'status', '辅助核对仅限受托查账')
    record = deepcopy(trusted_read())
    require(Path.cwd() == rae.ROOT and action in FIELDS and type(record) is dict
            and set(record) == COMMON and record['action'] == action, '须核本次受托动作')
    data, binding, head = record['data'], record['binding'], record['head']
    require(type(data) is dict, '须按本次动作提供受托数据')
    fields = FIELDS[action]
    if action == 'prepare' and 'trial' in data:
        fields = fields | {'trial','trial_digest'}
    require(set(data) == fields and type(binding) is dict
            and set(binding) == {'project','installation','method','target'}, '受托字段不符')
    if 'trial' in data:
        require(type(data['trial']) is dict and data['trial'] and data['trial_digest'] == s.digest(data['trial']),
                '预检原件或摘要缺失')
    directory = Path(record['directory'])
    creating = action == 'create'
    pin = s.digest(record)

    def confirm():
        require(s.digest(trusted_read()) == pin and record['withdrawn'] is False
                and type(record['not_before']) is int and type(record['expires']) is int
                and 0 < record['not_before'] <= time.time() < record['expires'],
                '授权、时限或停撤已变，先查原账，禁止重派')

    confirm()
    pins = _identity(directory, creating)
    require(s.digest(pins) == s.digest(record['identity']), '保管目录或原账身份不符')
    require(dispatch.inspect(rae,binding['project']) == binding, '受托安装不符')
    if creating:
        require(head == s.digest([]) and not any(directory.iterdir()), '仅全新空账可首建')
    confirm()
    with closing(dispatch.Journal(directory,binding,create=creating)) as journal:
        if creating:
            pins.append(list(identity(journal.path)[:2]))

        def check():
            confirm()
            require(_identity(directory,False) == pins, '原账身份变化，核对保管原件')

        check()
        before = journal.read()
        require(head == s.digest(before), '先核本单原账头及在办，不重派')
        actors = data.get('actors')
        if 'actors' in fields:
            require(type(actors) is dict and set(actors)=={'operator','reviewer','dispatch'}
                    and all(type(v) is str and v.strip()==v and v for v in actors.values())
                    and actors['operator'] != actors['reviewer'], '须核独立原生角色')
        if action == 'prepare':
            require(not any(e['kind']=='lock' and e['authority']['dispatch']==actors['dispatch']
                            for e in before), '原委托已使用，须查回')
        expected = list(before)

        def append(old, rows):
            require(old == head and expected == before, '非单次追加')
            if action == 'prepare':
                require(pending(before+rows,binding,actors)==[e['id'] for e in rows],
                        '预锁编号不可收件')
            check()
            journal.append(old,rows)
            expected.extend(rows)

        batch = dispatch.Batch(rae,binding,read=journal.read,append=append)
        result = {}
        if action == 'prepare':
            def trial_pin():
                check()
                return data['trial_digest']
            locks = batch.prepare(head,actors,data['plans'],trial=data.get('trial'),
                                  current_trial=trial_pin if 'trial' in data else None)
            result.update(ordered_ids=[e['id'] for e in locks],
                          trials={e['id']:e['trial_digest'] for e in locks if 'trial_digest' in e})
        elif action in ('packet','collect'):
            def read():
                check()
                verified = dict(binding=binding,head=head,**data)
                if action == 'packet':
                    verified.update({k:record[k] for k in ('withdrawn','not_before','expires')})
                return verified
            if action == 'packet':
                result['packet'] = batch.blind_packet(head,actors,trusted_read=read)
            else:
                reviews = batch.collect_verified(head,actors,trusted_read=read)
                result['received'] = [e['lock_id'] for e in reviews]
        elif action == 'status':
            def grant():
                check()
                return data['grant']
            with rae.single_writer(readonly=True):
                files = batch.snapshot()
                reader = batch.reader(head,current_grant=grant,no_trigger=data['no_trigger'])
                report,_ = rae.reviewed_status(batch.p,binding['method'],reader)
                require(files == batch.snapshot(), '查账期间现场已变')
                result['summary'] = native_link._summary(report)
                import neutral
                observed = neutral.projection(before, report)
                if observed:
                    result['保持不变旁证'] = observed
            if command_read is not None:
                import command_check
                check()
                result['辅助核对'] = command_check.review(rae.ROOT, binding, head, command_read)
                with rae.single_writer(readonly=True):
                    require(files == batch.snapshot(), '查账期间现场已变')
        require(s.digest(journal.read()) == s.digest(expected), '原账回读不符，先核原委托')
        check()
        return dict(identity=pins,head=s.digest(expected),**result)


def sample_digest(actual):
    """Host-normalized (ordered argv, exact stdin bytes, framed files/start state bytes)."""
    if type(actual) is tuple and len(actual) == 3:
        argv, stdin, extra = actual
        if (type(argv) is list and all(type(a) is str for a in argv)
                and type(stdin) is bytes and type(extra) is bytes):
            return s.digest([argv, stdin.hex(), extra.hex()])
    return None


def sample_origins(plans, features, *, binding, head, frozen, current, proposals,
                   history, covered, as_of, decode):
    """Optional custody-only comparison before prepare. Never a grant or a lock.

    Independently check native authorship, time, scope, exposure and ability to
    influence code. Supply verified rows only. Pin frozen/current with the same
    digest of binding, second card and implementation/dependency snapshot.
    history = [(record_id, use, actual)] across this job, including card inputs,
    withdrawn locks and fixes. covered means the declared corpus was supplied.
    decode(feature, plan_input) returns sample_digest's tuple or None if unknown.
    argv_group is the existing pure-argv, empty-stdin case.
    proposals = [dict(id=lock_id, row=group_id_or_empty, question=proposal_id,
    actor=native_id, final=terminal_sha256, point=observation, time=unix_ns,
    origin='独审' or '预留', input=sample_digest(actual))]. Use only a terminal
    containing this question, point and input or digest. Leave uncertain roles
    unresolved. Retain report privately, recheck pins before and after locking.
    """
    import argv_edges
    import re

    def sha(value):
        return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None

    def label(value):
        return type(value) is str and bool(value.strip())

    known = [(ref, use, actual, sample_digest(actual)) for ref, use, actual in history]
    unknown = [ref for ref, use, _, key in known if not key or not label(ref)
               or use not in ('开发', '退修', '回归', '曝光', '保管')]
    version = '待核'
    if sha(frozen) and sha(current):
        version = '对应' if frozen == current else '变化'
    def conflicts(source):
        return any(p.get('final') == source['final'] and p.get('question') == source['question']
                   and any(p.get(k) != source.get(k) for k in ('input', 'point', 'actor'))
                   for p in proposals)

    ids = [p['id'] for p in plans]
    rows = []
    for plan in plans:
        if plan['case'] != '新样本':
            continue
        feature = plan['feature']
        if 'argv_group' in plan:
            matrix = argv_edges.cases(features[feature]['样本'], **plan['argv_group']['spec'])
            inputs = [(item['id'], (item['argv'], b'', b'')) for item in matrix]
        else:
            try:
                actual = decode(feature, plan['input'])
            except (ValueError, TypeError, LookupError):
                actual = None
            inputs = [('', actual)]
        for row, actual in inputs:
            key = sample_digest(actual)
            refs = [p for p in proposals if p.get('id') == plan['id'] and p.get('row') == row]
            source = refs[0] if len(refs) == 1 else {}
            origin = '来源冲突' if len(refs) > 1 else '来源未证'
            if ids.count(plan['id']) != 1:
                origin = '锁号冲突'
            elif sha(source.get('final')) and label(source.get('question')) and conflicts(source):
                origin = '同题来源冲突'
            elif key and sha(source.get('input')) and source['input'] != key:
                origin = '提案输入冲突'
            elif (key and source.get('input') == key and sha(source.get('final'))
                  and all(label(source.get(k)) for k in ('actor', 'question', 'point'))
                  and type(as_of) is int and type(source.get('time')) is int and 0 < source['time'] <= as_of
                  and source.get('origin') in ('独审', '预留')):
                origin = source['origin'] + '材料对应'
            hits = [(ref, use) for ref, use, _, other in known if key and key == other]
            same_args = [ref for ref, _, value, other in known
                         if key and other and key != other and value[0] == actual[0]]
            if any(use in ('开发', '退修', '回归', '曝光') for _, use in hits):
                result = '只算回归'
            elif (not key or origin not in ('独审材料对应', '预留材料对应') or version != '对应'
                  or unknown or covered is not True or not sha(head) or not binding):
                result = '待核'
            else:
                result = '仅保管交集' if hits else '列明范围未命中'
            rows.append(dict(id=plan['id'], row=row, feature=feature, input_sha=key,
                             来源=origin, 依据=[s.digest(p) for p in refs], 命中=hits,
                             仅同参=same_args, 对照=result))
    for item in rows:
        item['同批交集'] = [[r['id'], r['row']] for r in rows if r is not item
                         and item['input_sha'] and r['input_sha'] == item['input_sha']]
    converted = [[r['id'], r['row'], r['input_sha']] for r in rows]
    return dict(版本=version, 覆盖齐备=covered is True and not unknown, 不可比=unknown,
                依据=s.digest([binding, head, frozen, current, features, plans, converted, proposals,
                           [(r, u, k) for r, u, _, k in known], covered, as_of]),
                逐题=rows, 限制='仅核传入材料，未命中不证明未见，不认证身份、不授权或签收')
