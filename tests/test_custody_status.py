import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rae
import intake
import test_independent14 as fixtures


class CustodyStatus(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        self.p = rae.project.folder('Example')
        self.p.mkdir(parents=True)
        self.g = fixtures.Gate()
        self.g.setUp()
        self.g.f[rae.v.TARGET] = json.dumps(dict(名称='Example',链接='file:///sample',请求='示例',版本=6))
        for case in fixtures.i.CASES:
            self.g.add_case(case)
        for key, body in self.g.f.items():
            f = self.p / key
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(body.encode())

    def run_check(self, events):
        return intake.handoff(Path.cwd(),self.p.name,self.g.f,
                              {'有效阶段':0,'状态':'测试'},events)

    def test_no_records_distinct_from_unavailable(self):
        self.assertEqual(self.run_check(None)['独核记录状态'],'待查')
        self.assertEqual(self.run_check([])['独核记录状态'],'未登记')
        self.assertEqual(self.run_check(self.g.events)['独核累计']['已核'],1)
        self.assertEqual(self.run_check(self.g.events[::-1])['独核记录状态'],'保管链待核')

    def test_latest_only(self):
        self.g.add_case('正常')
        events = self.g.events + [dict(kind='withdraw',id='w',time=160,lock_id='10')]
        self.assertEqual(self.run_check(events)['独核待办'],[])
        events.append(dict(kind='withdraw',id='x',time=170,lock_id='90'))
        report = self.run_check(events)
        self.assertEqual(report['独核待办'], [])
        self.assertEqual(report['独核待复核'][0]['锁'], '90')
        self.assertEqual(report['独核待复核'][0]['原因'], '已撤回')

    def test_inflight(self):
        def acquire(context):
            return dict(context=context, events=self.g.events)
        with patch.object(rae,'advance',return_value=({},True)):
            rae.reviewed_status(self.p,'v1',acquire)
            with self.assertRaises(ValueError):
                rae.reviewed_status(self.p,'v1',lambda ctx: dict(context=dict(ctx,method='wrong'),events=[]))
            def drift(context):
                self.g.events.pop()
                return dict(context=context, events=self.g.events)
            with self.assertRaises(ValueError):
                rae.reviewed_status(self.p,'v1',drift)
            def change(context):
                (self.p/'src.py').write_bytes(b'changed')
                return dict(context=context, events=self.g.events)
            with self.assertRaises(ValueError):
                rae.reviewed_status(self.p,'v1',change)

    def test_late_old_decision_does_not_overwrite_current(self):
        self.g.add_case('正常')
        events = self.g.events
        late = dict(events[1],id='late',time=192)
        new = self.run_check(events)['逐项独审']['F']['当前']
        self.assertEqual(self.run_check(events+[late])['逐项独审']['F']['当前'],new)
        drop = dict(kind='withdraw',id='w',time=180,lock_id='10')
        self.assertEqual(self.run_check(events+[drop,late])['逐项独审']['F']['当前'],new)
        drop['lock_id']='90'
        self.assertNotIn('正常',self.run_check(events+[drop,late])['逐项独审']['F']['当前'])

    def test_open_lock_never_listed_as_unassigned(self):
        report=self.run_check(self.g.events[:-1])
        self.assertEqual(report['独核在办'],[{'功能':'F','动作':'异常恢复','锁':'70'}])
        self.assertEqual(report['独核待办'],[])
        self.assertEqual(report['独核累计']['已核'],0)

    def test_changed_during_last_read(self):
        calls=[]
        def change(context):
            calls.append(1)
            if len(calls)==2:
                (self.p/'src.py').write_text('late write',encoding='utf8')
            return dict(context=context,events=self.g.events)
        with patch.object(rae,'advance',return_value=({},True)):
            with self.assertRaises(ValueError):
                rae.reviewed_status(self.p,'v1',change)

    def test_retired_feature_not_global_failure(self):
        archived = dict(self.g.events[0],id='retired',feature='removed',time=100)
        self.assertEqual(self.run_check(self.g.events+[archived])['独核累计']['已核'],1)

    def test_existing_receipt_separate_from_unassigned(self):
        prior = self.g.events[1]
        for mode in ('missing','changed','wrong','withdrawn'):
            with self.subTest(mode=mode):
                events = list(self.g.events)
                path = prior['review']
                old = self.g.f[path]
                if mode == 'missing':
                    del self.g.f[path]
                if mode == 'changed':
                    self.g.f[path] += ' '
                if mode == 'wrong':
                    events[1] = dict(prior,reviewer='wrong')
                if mode == 'withdrawn':
                    events.append(dict(id='99',time=99,kind='withdraw',lock_id='10',reason='版本撤销'))
                    events.append(dict(prior,id='late',time=100))
                try:
                    out = self.run_check(events)
                    self.assertEqual(len(out['逐项独审']['F']['当前']),3)
                    self.assertEqual(out['独核待办'],[])
                    row, = out['独核待复核']
                    self.assertEqual((row['动作'],row['锁']),('正常','10'))
                    if mode == 'withdrawn':
                        self.assertEqual(row['原因'],'已撤回')
                        self.assertEqual(row['撤回说明'],'版本撤销')
                finally:
                    self.g.f[path]=old
        self.assertEqual(self.run_check(self.g.events)['独核待复核'],[])

    def test_withdrawal_keeps_inflight_and_receipts(self):
        self.g.f[intake.NOTE] = '历史上用户撤回此任务。\n后续另有新授权。'
        report = self.run_check(self.g.events[:-1])
        self.assertEqual(report['停撤待核'], ['历史停撤','另述新授权待核'])
        self.assertEqual(report['独核在办'][0]['锁'], '70')
        self.assertEqual(len(report['逐项独审']['F']['当前']), 3)
        self.assertNotIn('独核待办', report)
        self.assertEqual(report['复核命令'], '')
        self.assertNotIn('next',report['下一步'])

    def test_locate_stop_hint(self):
        hold = Path(rae.s.BOARD_HOLDS)
        hold.parent.mkdir(exist_ok=True,parents=True)
        hold.write_text('{}')
        note = self.p / intake.NOTE
        note.parent.mkdir(exist_ok=True, parents=True)
        for text, expected in [('正常','已有项目，查回后续办'),('用户撤回此任务，停止执行。','交接停撤待核'),
                               ('引用「用户撤回此任务」','交接停撤待核'),('停止执行','交接停撤待核'),
                               ('用户已取消本次复刻，请勿继续。','交接停撤待核'),
                               ('用户撤回了上次的测试报告，项目仍在正常开发。','已有项目，查回后续办'),
                               ('用户暂停开发。\n用户撤回此任务','暂停')]:
            note.write_text(text,encoding='utf8')
            self.assertEqual(intake.locate('file:///sample')['状态'], expected)
        note.write_bytes(b'\xff')
        with self.assertRaises(UnicodeError):
            intake.locate('file:///sample')
