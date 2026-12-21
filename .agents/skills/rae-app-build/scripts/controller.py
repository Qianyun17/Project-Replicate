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


def run(rae, action, *, trusted_read):
    """One host-confirmed operation. On *any* uncertain response inspect the original ledger first."""
    require = s.require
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
        require(s.digest(journal.read()) == s.digest(expected), '原账回读不符，先核原委托')
        check()
        return dict(identity=pins,head=s.digest(expected),**result)
