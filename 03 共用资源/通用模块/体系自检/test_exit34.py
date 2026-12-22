import copy
import json
import unittest
from unittest.mock import patch

import test_verified as base
from test_verified import stage as s, v
import correction


class ExitCases(unittest.TestCase):
    def fixture(self, event='process_exit'):
        class Original(base.RealRun):
            def put(self, n, **updates):
                if n == 2:
                    rows = {k: copy.deepcopy(f) for k, f in updates['功能'].items()}
                    shared = [k for k in rows if k != 'F007']
                    for k, row in rows.items():
                        x = row['样本']['异常恢复']
                        x.update(输入='["--"]' if k == 'F007' else '["-z"]', 触发后='["","usage",1]',
                                 动作事件=event, 共用=[] if k == 'F007' else shared)
                        x['原版读回'][1]['换算读数'] = x['触发后']
                    updates['功能'] = rows
                super().put(n, **updates)
        r = Original()
        r.setUp()
        self.addCleanup(r.doCleanups)
        return r

    def test_new_review(self):
        r = self.fixture()
        with self.assertRaisesRegex(ValueError, 'F001.*F008.*同一进程'):
            r.prepare_two(count=8)
        files = s.snapshot(r.p)
        self.assertNotIn(v.review(2), files)
        self.assertNotIn(v.card(3), files)
        self.assertEqual(v.validate(files), v.read(files, s.STATE)['完成'])
        self.assertEqual(len(v.validate(files)), 1)
        two = v.read(files, v.card(2))
        for row in two['功能'].values():
            x = row['样本']['异常恢复']
            x['触发后'] = '中间状态'
            x['原版读回'][1]['换算读数'] = x['触发后']
        base.RealRun.put(r, 2, **two)
        r.act()
        r.check(2)

    def old(self, event='process_exit'):
        r = self.fixture(event)
        # Only reconstruct the prior writer. The real validator must still accept the old locks.
        with patch.object(correction, 'exit_pairs', return_value={}):
            r.prepare(count=8)
        r.put(5, 入口文件=s.CODE+'app.py')
        (r.p/s.CODE/'app.py').write_text('def units(x):return str(int(x)*10)')
        script = "from app import units\nprint({'F%03d'%k:{'正常':units('2'),'保存重开':units('3')} for k in range(1,9)})"
        r.script(5, script)
        self.assertFalse(r.act('run')[1])
        r.script(5, script + '\n')
        self.assertFalse(r.act('run','复查读数')[1])
        files = s.snapshot(r.p)
        self.assertEqual(len(v.validate(files)), 4)
        rows = v.read(files, v.card(2))['功能']
        obs = {k:dict(feature=k, entry=row['入口'], version=row['原版版本'], source=row['来源'],
                      event=event, input=json.loads(row['样本']['异常恢复']['输入']),
                      result=['','usage',1], files={}, stdin='', stdin_open=True, self_exit=True,
                      pid=i, start_ns=2*i, end_ns=2*i+1, trace_sha256=s.digest(k))
               for i,(k,row) in enumerate(rows.items(),1)}
        return r, files, obs

    def preview(self, files, obs):
        return correction.cli_successor(files, obs, argv_only=True,
            current_grant=lambda:s.digest(['cli-exit-argv-v1', s.digest(files), obs]))

    def test_successor_and_new_installation(self):
        r, files, obs = self.old()
        result = self.preview(files, obs)
        draft = result['草稿']
        self.assertEqual(set(draft), {v.TARGET, v.card(1), v.card(2)})
        self.assertEqual(files, s.snapshot(r.p))
        self.assertEqual(len(v.read(files, v.history(5))), 2)
        old = v.read(files, v.card(2))
        new = v.read(draft, v.card(2))
        for k in obs:
            after = new['功能'][k]['样本'].pop('异常恢复')
            self.assertEqual(after['依据等级'],'待核')
            old['功能'][k]['样本'].pop('异常恢复')
        self.assertEqual(old, new)
        fresh = base.RealRun()
        fresh.setUp()
        self.addCleanup(fresh.doCleanups)
        self.assertEqual(s.snapshot(fresh.p)[v.TARGET], draft[v.TARGET])
        for n in (1,2):
            (fresh.p/v.card(n)).write_text(draft[v.card(n)])
            fresh.act()
            fresh.check(n)
        self.assertEqual(v.validate(s.snapshot(fresh.p))[-1]['摘要'],result['拟审摘要'])

    def test_original_event_preserved(self):
        r, files, obs = self.old(' process_exit ')
        self.assertEqual(len(self.preview(files, obs)['变动']), 8)
        obs['F001']['event'] = 'process_exit'
        with self.assertRaises(ValueError):
            self.preview(files, obs)
        self.assertEqual(files, s.snapshot(r.p))

    def test_rejections(self):
        r, files, obs = self.old()
        for delta in [dict(pid=2),dict(trace_sha256=s.digest('F002')),dict(pid=True),dict(start_ns=3),
                      dict(stdin_open=False),dict(self_exit=False),dict(files={'x':'y'}),dict(stdin='x'),
                      dict(result=[1,'','usage']),dict(result=['','usage',True]),dict(result=['','',1]),
                      dict(input=['--']),dict(event='input'),dict(source='else'),dict(version='2')]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.preview(files, {**obs,'F001':{**obs['F001'],**delta}})
        for k in ('F001','F007'):
            with self.assertRaises(ValueError):
                self.preview(files, {i:a for i,a in obs.items() if i!=k})
        pin = s.digest(['cli-exit-argv-v1',s.digest(files),obs])
        old = s.digest([s.digest(files),obs])
        for mode, grants in [(False,[pin]),(True,[old]),(True,[pin,None])]:
            with self.assertRaises(ValueError):
                correction.cli_successor(files,obs,argv_only=mode,current_grant=iter(grants).__next__)
        with self.assertRaises(ValueError):
            self.preview({**files,s.HOLD:'暂停'},obs)
        for field, bad in [('实得',{}),('复测自','bad'),('通过',True)]:
            runs = v.read(files,v.history(5))
            runs[-1][field] = bad
            with self.assertRaises(ValueError):
                self.preview({**files,v.history(5):json.dumps(runs)},obs)
        self.assertEqual(files,s.snapshot(r.p))
