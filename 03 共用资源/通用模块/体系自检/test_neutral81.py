"""Synthetic traces and role authority, real controller, files, and journal."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_host50 as host
import controller
import dispatch
import neutral
import rae
import receipt

s, v = rae.s, rae.v
sha = dispatch.audit.sha


def rule(mode):
    return dict(mode=mode, trigger='按 Enter' if mode == 'enter' else '点禁用按钮',
                targets=dict(original='source', execution='copy'), raw='2',
                state=dict(result='20', hidden='[]', stored='[]'), reopen='30', basis='d'*64)


def evidence(spec, role, start):
    key = spec['mode'] == 'enter'
    target = spec['targets'][role]

    def arm(t, actual):
        def point(offset, kind, **extra):
            return dict(at=t+offset, kind=kind, target=target, raw=spec['raw'], state=spec['state'].copy(),
                        focus=target if key else '', disabled=not key, **extra)
        points = [point(1, 'before')]
        if actual:
            events = ([('keydown','Enter'), ('change',''), ('keyup','Enter')] if key
                      else [('pointerdown','primary'), ('pointerup','primary')])
            points.extend(point(i, kind, trusted=True, key=value)
                          for i, (kind, value) in enumerate(events, 2))
        points.extend([point(6, 'after'), dict(at=t+7, kind='reopen', result='30')])
        return dict(instance=role+str(t), points=points)
    return dict(started=start, ended=start+20, input='2', observed='20',
                trace=dict(actual=arm(start, True), omitted=arm(start+10, False)))


class Observe(unittest.TestCase):
    call, commit, prepare = host.Host.call, host.Host.commit, host.Host.prepare

    def test_negative(self):
        for mode in ('enter','disabled'):
            spec = rule(mode)
            for role in ('original','execution'):
                for arm in ('actual','omitted'):
                    for i, delta in [(0, dict(raw='2 ')), (0, dict(state={})), (-1, dict(result='31')),
                                     (-2, dict(disabled=mode=='enter'))]:
                        data = evidence(spec, role, 1)
                        data['trace'][arm]['points'][i].update(delta)
                        self.assertRaises(ValueError, neutral.check, spec, role, data)
                for delta in [dict(key='secondary'), dict(target='replacement'), dict(trusted=False),
                              dict(kind='click'), dict(at=2), dict(state=dict(spec['state'], stored='[1]'))]:
                    data = evidence(spec, role, 1)
                    data['trace']['actual']['points'][2].update(delta)
                    self.assertRaises(ValueError, neutral.check, spec, role, data)
                data = evidence(spec, role, 1)
                del data['trace']['actual']['points'][1:-2]
                self.assertRaises(ValueError, neutral.check, spec, role, data)

    def test_raw_and_omission(self):
        for role in ('original', 'execution'):
            spec = dict(rule('enter'), raw='   ')
            data = evidence(spec, role, 1)
            trace = data['trace']
            for run in trace.values():
                for point in run['points'][:-1]:
                    point['raw'] = '   '
            neutral.check(spec, role, data)
            for point in trace['actual']['points']:
                if point['kind'] == 'reopen':
                    continue
                for delta in [dict(raw=''), dict(focus='other')]:
                    with patch.dict(point, delta):
                        self.assertRaises(ValueError, neutral.check, spec, role, data)
            with patch.dict(trace, omitted=trace['actual']):
                self.assertRaises(ValueError, neutral.check, spec, role, data)
            trace['omitted']['points'].insert(1, dict(trace['actual']['points'][1], at=14))
            self.assertRaises(ValueError, neutral.check, spec, role, data)

    def test_enter(self):
        self.exercise(rule('enter'))

    def test_disabled(self):
        self.exercise(rule('disabled'))

    def exercise(self, spec):
        t = host.base.RealRun()
        t.setUp()
        self.addCleanup(t.doCleanups)
        original = t.put
        trigger = spec['trigger']

        def put(n, **kw):
            if n == 1:
                kw['入口']['R1']['触发'] = trigger
            if n == 2:
                kw['功能']['F001']['样本']['正常']['触发'] = trigger
                kw['倒查']['F001']['触发'] = trigger
            original(n, **kw)
        t.put = put
        t.prepare(web=True)
        page = s.CODE+'index.html'
        t.put(5, 入口文件=page, 页面文件=page)
        (t.p/page).write_text('<button value="10">units</button>')
        (t.p/s.CODE/'app.py').write_text('factor=10')
        t.script(5, "from pathlib import Path\nfactor=int(Path('04 程序源码/index.html').read_text().split(chr(34))[1])\n"
                 "print({'F001':dict(正常={"+repr(trigger)+":str(2*factor)},异常恢复=dict(前置={'换算读数':'0'},"
                 "触发后={'换算读数':'error'},恢复后={'换算读数':'20'},事件=['units']),保存重开=str(3*factor))})")
        self.assertTrue(t.act('run')[1])
        with rae.single_writer():
            pass
        path = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        binding = dict(project='Units', installation='i', target=s.digest(v.target(s.snapshot(t.p))), method='m')
        self.context = dict(binding=binding, directory=str(path), head=s.digest([]),
                            identity=[list(controller.identity(path, folder=True)[:2])],
                            not_before=1, expires=int(time.time())+600, withdrawn=False)
        self.actors = dict(dispatch='D', operator='O', reviewer='R')
        self.plan = dict(id='Z', feature='F001', case='正常', input='2', expected='20',
                         dependencies=[s.CODE+'app.py',page], neutral=spec)
        self.enterContext(patch.object(rae,'ROOT',Path.cwd()))
        self.enterContext(patch.object(rae,'release',return_value='m'))
        self.enterContext(patch.object(dispatch,'context',side_effect=lambda *_:(s.snapshot(t.p),binding)))
        self.enterContext(patch.object(receipt,'installation_id',return_value='i'))
        self.commit(self.call('create',{}))
        with patch.dict(spec, reopen='wrong'):
            self.assertRaisesRegex(ValueError, '重开', self.prepare)
        with patch.dict(self.plan, input='wrong'):
            self.assertRaises(ValueError, self.prepare)
        lock = self.commit(self.prepare())
        order = dict(actors=self.actors, ordered_ids=['Z'], trials=lock['trials'],
                     state=dict(operator='未发送', reviewer='未发送'), blind_checked=True)
        row, = self.call('packet',order)['packet']['rows']
        self.assertEqual(set(row), {'id','binding','case','input'})
        root = Path.cwd()/'.local'/'returns'

        def send(wrong):
            manifests, observations = {}, {}
            for role in ('original','execution','review'):
                actor = 'O' if role=='execution' else 'R'
                data = dict(actor=actor, role=role, binding=row['binding'])
                if role=='review':
                    data.update(reason='fixture', observations=observations, decision='实测')
                else:
                    data.update(evidence(spec,role,time.time_ns()))
                    if wrong and role=='execution':
                        data['trace']['actual']['points'][1]['target']='other'
                b = json.dumps(data).encode()
                (root/role).mkdir(parents=True,exist_ok=True)
                (root/role/'Z.json').write_bytes(b)
                manifests[role] = dict(actor=actor, files={'Z':sha(b)})
                if role!='review':
                    observations[role] = sha(b)
            return self.call('collect',dict(actors=self.actors, directory=str(root),
                                            decisions={'Z':'实测'}, manifests=manifests))

        with self.assertRaisesRegex(ValueError,'误点'):
            send(True)
        self.commit(send(False))

        def status():
            f = s.snapshot(t.p)
            scope = dict(installation='i',raw_target=sha(f[v.TARGET]),no_trigger={},
                         context=dict(root=str(Path.cwd()),method='m',project='Units',
                                      target=binding['target'],snapshot=s.digest(f)))
            return self.call('status',dict(grant=s.digest([scope,self.context['head']]),no_trigger={}))

        result = status()
        self.assertEqual(result, status())
        self.assertIn('F001',result['保持不变旁证'])
        self.assertEqual(result['summary']['已核'],0)
        self.assertTrue(v.verdict(s.snapshot(t.p))['界面未覆盖'])
        for file in (t.p/page, t.p/'00 项目管理/本机独验/original/Z.json'):
            raw = file.read_bytes()
            file.write_bytes(raw+b' ')
            self.assertNotIn('保持不变旁证',status())
            file.write_bytes(raw)
            self.assertEqual(result,status())
        with controller.closing(dispatch.Journal(path,binding)) as journal:
            batch = dispatch.Batch(rae,binding,read=journal.read,append=journal.append)
            batch.withdraw(self.context['head'],{'Z':'撤回'})
            self.context['head'] = s.digest(journal.read())
        self.assertNotIn('保持不变旁证',status())
