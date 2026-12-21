"""Trusted controller API only. Never load the host, grant, ledger or actors from a project.

The host independently verifies native actors, completed turns, scope and raw bytes.
read() returns its latest complete list; append(head, additions) must durably compare
and append or fail. A failed/lost response requires inspection, never a new dispatch.
"""
import json
import os
import time
from pathlib import Path

import argv_edges
import independent as audit
import intake
import project
import receipt
import stage as s
import verified as v


def context(p, method):
    s.require(Path.cwd() == Path(__file__).resolve().parents[4], '请在已核安装根执行')
    holds = Path(s.BOARD_HOLDS)
    project.safe(holds)
    install = Path('.local/rae-setup.json')
    project.safe(install)
    s.require(json.loads(install.read_bytes())['方法'] == method
              and not s.paused(p.name, s.paused_projects(holds.read_bytes())), '安装变化或暂停')
    files = s.snapshot(p)
    target = v.target(files)
    s.require(target['名称'] == p.name and not s.held(files) and not intake.withdrawal(files),
              '目标或停撤待核')
    return files, dict(installation=receipt.installation_id(), method=method,
                       project=p.name, target=s.digest(target))


def inspect(rae, name):
    """Pin externally before assigning the two standby roles."""
    with rae.single_writer(readonly=True):
        return context(project.folder(name), rae.release())[1]


def store(p, rel, data):
    path = p / rel
    project.safe(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    project.safe(path)
    if not path.exists():
        with path.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    s.require(path.is_file() and path.stat().st_nlink == 1 and path.read_bytes() == data,
              '同名原件冲突，核原委托')


class Batch:
    def __init__(self, rae, binding, *, read, append):
        self.rae = rae
        self.binding = binding.copy()
        self.p = project.folder(binding['project'])
        self.read = read
        self.append = append

    def snapshot(self):
        files, current = context(self.p, self.rae.release())
        s.require(current == self.binding, '安装、方法或目标不符')
        return files

    def ledger(self):
        events = self.read()
        s.require(type(events) is list, '缺完整账本')
        for event in events:
            if event['kind'] == 'lock':
                auth = event['authority']
                s.require(all(auth[k] == value for k, value in self.binding.items()), '外部账不属于本单')
        return events

    def apply(self, head, rows, change, *, before_store=None, recheck=None):
        with self.rae.single_writer():
            files = self.snapshot()
            prior = self.ledger()
            s.require(head == s.digest(prior) and rows, '先核本单最新账头及在办，不重派')
            events = list(prior)
            writes = {}
            for item in rows:
                event, extra = change(files, events, item)
                events.append(event)
                writes.update(extra)
                files.update(extra)
            progress = audit.independent_progress(files, events)
            s.require(progress and not any(r['状态'].startswith('保管链待核') for r in progress.values()),
                      '保管链待核')
            if before_store is not None:
                before_store()
            for rel, data in writes.items():
                store(self.p, rel, data.encode())
            s.require(self.snapshot() == files, '现场变化，保留原件')
            if recheck:
                recheck()
                s.require(self.snapshot() == files, "提交前现场变化，保留原件")
            self.append(head, events[len(prior):])
            s.require(self.ledger() == events, '账本未确认，先核实收件，不重派')
            return events[len(prior):]

    def eligibility(self, files, key, trial, current_trial):
        if len(v.judge(files)[0]) >= 5:
            s.require(trial is None and current_trial is None, '已通过第五，使用完整路径')
            return {}
        import feature_trial
        s.require(trial and callable(current_trial) and current_trial() == s.digest(trial),
                  '须有第五阶段依据或本次受托核实的独立单项预检')
        basis = feature_trial.validate(files, key, trial, self.binding)
        s.require(current_trial() == s.digest(trial), '预检确认已变化')
        return dict(trial_digest=s.digest(trial), trial_basis=basis)

    def argv_cases(self, feature, spec, *, trial=None, current_trial=None):
        """Only the trusted host chooses applicable synthetic arguments."""
        with self.rae.single_writer(readonly=True):
            files = self.snapshot()
            s.require(v.kind(files) == '命令行', '须核命令行')
            self.eligibility(files, feature, trial, current_trial)
            samples = v.read(files, v.card(2))['功能'][feature]['样本']
            return argv_edges.cases(samples, **spec)

    def prepare(self, head, actors, plans, *, trial=None, current_trial=None):
        """One new id per action. Do not release workers until the append is confirmed."""
        s.require(set(actors) == {'dispatch','operator','reviewer'} and all(
            type(x) is str and x.strip() for x in actors.values())
            and actors['operator'] != actors['reviewer'], '需原生独立身份')
        def lock(files, events, plan):
            key, case, eid = plan['feature'], plan['case'], plan['id']
            early = self.eligibility(files, key, trial, current_trial)
            if early:
                s.require(set(plan['dependencies']) == set(early['trial_basis']['dependencies']),
                          '须按该项已核实现和全部依赖预锁')
            s.require(type(eid) is str and 0 < len(eid) <= 100
                      and eid.isascii() and eid.replace('-', '').isalnum(), '须有第五阶段依据及新编号')
            old = [e for e in events if e['kind'] == 'lock' and (e['feature'], e['case']) == (key, case)]
            if old:
                last = old[-1]['id']
                s.require(plan.get('replaces') == last and any(e['kind'] == 'withdraw'
                          and e['lock_id'] == last for e in events), '已有委托，核旧件，禁止重派')
            stamp = time.time_ns()
            if 'argv_group' in plan:
                s.require('input' not in plan and 'expected' not in plan, '不能覆盖边界组输入及预期')
                group = json.loads(json.dumps(plan['argv_group'], allow_nan=False))
                data = audit.group_lock(files, key, plan['dependencies'], case, group, stamp)
            else:
                data = audit.independent_lock(files, key, plan['dependencies'], plan['input'], plan['expected'], case)
            if 'neutral' in plan:
                import neutral
                spec = json.loads(json.dumps(plan['neutral'], allow_nan=False))
                neutral.declaration(files, data, spec)
                early['neutral'] = spec
            return dict(kind='lock', id=eid, feature=key, case=case, reviewer=actors['reviewer'],
                        time=stamp, lock=data, authority={**self.binding, **actors}, **early), {}
        def recheck():
            s.require(current_trial() == pin == s.digest(trial), '预检已撤回或变更')
        pin = s.digest(trial) if trial is not None else None
        return self.apply(head, plans, lock, recheck=recheck if trial is not None else None)

    def blind_packet(self, head, actors, *, trusted_read):
        """Return unsent work only. Host independently reserves both sends after this read."""
        from copy import deepcopy
        import blind
        actors = dict(actors)
        with self.rae.single_writer(readonly=True):
            record = deepcopy(trusted_read())
            blind.verify(record, self.binding, head, actors)
            files = self.snapshot()
            events = self.ledger()
            s.require(s.digest(events) == head, '先核原预锁账头')
            rows, groups = blind.project_rows(files, events, record)
            latest = deepcopy(trusted_read())
            s.require(s.digest(record) == s.digest(latest) and s.digest(self.ledger()) == head
                      and self.snapshot() == files, '交接期间委托、账头或现场已变')
            blind.verify(latest, self.binding, head, actors)
            return blind.packet(rows, groups, web=v.kind(files) == '网页')

    def collect_verified(self, head, actors, *, trusted_read):
        """Host holds grant, verified source and exclusive batch stable until CAS.

        trusted_read runs at entry and under the write lock before and after storage.
        It must not acquire the installation lock, even for dispatch.inspect.
        """
        import verified_return
        from copy import deepcopy
        actors = dict(actors)
        record = deepcopy(trusted_read())
        required = {'binding','head','actors','directory','decisions','manifests'}
        require = s.require
        require(type(record) is dict and set(record)==required and record['binding']==self.binding
                and record['head']==head and record['actors']==actors, '未核本次回件归属或账头')
        with self.rae.single_writer(readonly=True):
            files = self.snapshot()
            events = self.ledger()
            require(s.digest(events)==head, '账头变化，先查原委托')
            ids = verified_return.pending(events,self.binding,actors)
            rows = audit.independent_progress(files,events)
            active = {i for row in rows.values() for i in row['在办'].values()}
            require(set(ids) <= active, '原派单有非当前在办锁')
        packets,pins = verified_return.read(record,ids,actors)

        def confirm_authority():
            require(trusted_read()==record, '本次授权或清单已变')

        def confirm():
            confirm_authority()
            require(verified_return.read(record,ids,actors)==(packets,pins), '回件实物已变')
            require(s.digest(self.ledger())==head, '原委托已变化')
        return self.collect(head, actors, packets, before_store=confirm_authority, recheck=confirm)

    def collect(self, head, actors, packets, *, before_store=None, recheck=None):
        """Each packet carries independently checked exact UTF-8 bytes and their pinned hashes."""
        def receive(files, events, packet):
            eid = packet['id']
            decision = packet['decision']
            roles = ['original','review'] if decision == '不适用' else ['original','execution','review']
            s.require(set(actors) == {'dispatch','operator','reviewer'} and set(roles) ==
                      set(packet['bytes']) == set(packet['hashes']), '原件或角色不全')
            extra = {}
            for role in roles:
                raw = packet['bytes'][role]
                s.require(audit.sha(raw) == packet['hashes'][role], '原件与原生核对清单不符')
                extra[f'00 项目管理/本机独验/{role}/{eid}.json'] = raw.decode('utf8')
            updated = receipt.receive({**files, **extra}, events, eid,
                                      authority={**self.binding, **actors},
                                      received_at=time.time_ns(), decision=decision)
            return updated[-1], extra
        return self.apply(head, packets, receive, before_store=before_store, recheck=recheck)

    def withdraw(self, head, reasons):
        def cancel(files, events, row):
            eid, reason = row
            s.require(reason.strip() and any(e['kind']=='lock' and e['id']==eid for e in events),
                      '须核原锁和撤回依据')
            return dict(kind='withdraw', id='withdraw-'+eid, lock_id=eid, time=time.time_ns(), reason=reason), {}
        return self.apply(head, list(reasons.items()), cancel)

    def reader(self, head, *, current_grant, no_trigger=None):
        """Require a fresh host check on every current_grant() call.

        The grant covers the scope built below and the confirmed head, never
        [self.binding, head]. Pass the same no_trigger mapping the host verified.
        """
        def provide(ctx):
            events = self.ledger()
            s.require(head == s.digest(events), '保管账变化，请复核')
            files = self.snapshot()
            s.require(ctx['project']==self.p.name and ctx['snapshot']==s.digest(files)
                      and ctx['method']==self.binding['method'] and ctx['target']==self.binding['target'],
                      '本单现场变化')
            b = dict(installation=self.binding['installation'], context=ctx,
                     raw_target=audit.sha(files[v.TARGET]), no_trigger=no_trigger or {})
            return receipt.status_reader(b, events, current_grant=current_grant)(ctx)
        return provide


class Journal:
    """Optional store in an independently protected, host-selected directory.

    Not an authority. Keep its identity and latest acknowledged head outside this
    installation. Never initialize a replacement when the original is missing.
    """
    def __init__(self, directory, binding, *, create=False):
        import sqlite3
        self.path = Path(directory) / 'events.sqlite3'
        project.safe(self.path)
        s.require(self.path.is_absolute() and self.path.parent.resolve(strict=True) == self.path.parent
                  and not self.path.is_relative_to(Path.cwd()), '须使用保管方独立目录')
        self.binding = s.digest(binding)
        if create:
            with self.path.open('xb'):
                pass
        s.require(self.path.is_file() and self.path.stat().st_nlink == 1, '原保管账缺失或路径异常')
        self.db = sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, timeout=3)
        if create:
            with self.db:
                self.db.execute('CREATE TABLE journal (binding TEXT PRIMARY KEY, data TEXT NOT NULL)')
                self.db.execute('INSERT INTO journal VALUES (?,?)', (self.binding, '[]'))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        # Each append owns its transaction. This scope only owns the connection.
        self.close()

    def close(self):
        self.db.close()

    def read(self):
        row = self.db.execute('SELECT data FROM journal WHERE binding=?', (self.binding,)).fetchone()
        s.require(row is not None, '原安装或目标不符')
        return json.loads(row[0], object_pairs_hook=project.unique)

    def append(self, head, additions):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            events = self.read()
            s.require(additions and s.digest(events) == head, '账头已变，请查回原委托')
            body = json.dumps(events + additions, ensure_ascii=False, allow_nan=False)
            self.db.execute('UPDATE journal SET data=? WHERE binding=?', (body, self.binding))
