import json
import unittest
import test_verified as base
from test_verified import stage as s, v
import correction


class Successor(unittest.TestCase):
    def test_rebuild(self):
        class Example(base.RealRun):
            def put(self,n,**updates):
                if n==2:
                    for row in updates['功能'].values():
                        record=row['样本']['异常恢复']
                        record.update(输入='[["-z"],{},""]',触发后='[1,"","usage"]',动作事件='以 -z 执行')
                        record['原版读回'][1]['换算读数']=record['触发后']
                super().put(n,**updates)
        r = Example()
        r.setUp()
        self.addCleanup(r.doCleanups)
        r.prepare(count=13)
        r.put(5,入口文件=s.CODE+'app.py')
        (r.p/s.CODE/'app.py').write_text("def units(x):return str(int(x)*10)")
        r.script(5,"from app import units\nprint({'F%03d'%k:{'正常':units('2'),'保存重开':units('3')} for k in range(1,14)})")

        self.assertFalse(r.act('run')[1])
        files = s.snapshot(r.p)
        old = v.read(files, v.card(2))['功能']
        obs = {key: dict(feature=key, entry=row['入口'], version=row['原版版本'], source=row['来源'],
                         event='以 -z 执行', input=[['-z'], {}, ''], result=[1, '', 'usage'],
                         stdin_open=True, self_exit=True, pid=10, start_ns=1, end_ns=2,
                         trace_sha256='a' * 64) for key, row in old.items()}

        def preview(data):
            return correction.cli_successor(files, data, current_grant=lambda: s.digest([s.digest(files), data]))

        result = preview(obs)
        self.assertEqual(len(result['变动']), 13)
        draft = result['草稿']
        self.assertEqual(set(draft), {v.TARGET, v.card(1), v.card(2)})
        self.assertEqual(files, s.snapshot(r.p))
        for change in [dict(pid=True), dict(self_exit=False), dict(stdin_open=False), dict(start_ns=2),
                       dict(result=[1, '', 'other']), dict(input=[[], {}, '']), dict(version='2')]:
            with self.assertRaises(ValueError):
                preview({**obs, 'F001': {**obs['F001'], **change}})
        with self.assertRaises(ValueError):
            preview({'F001': obs['F001']})
        for field, replacement in [('实得', {}), ('通过', True), ('复测自', 'broken'),
                                   ('撤除成品', '通过'), ('日志摘要', '')]:
            runs = v.read(files, v.history(5))
            runs[-1][field] = replacement
            bad = {**files, v.history(5): json.dumps(runs)}
            with self.assertRaises(ValueError):
                correction.cli_successor(bad, obs, current_grant=lambda: s.digest([s.digest(bad), obs]))
        grants = iter([s.digest([s.digest(files), obs]), None])
        with self.assertRaises(ValueError):
            correction.cli_successor(files, obs, current_grant=lambda: next(grants))
        fresh = base.RealRun()
        fresh.setUp()
        self.addCleanup(fresh.doCleanups)
        self.assertEqual(s.snapshot(fresh.p)[v.TARGET], draft[v.TARGET])
        for n in (1, 2):
            (fresh.p / v.card(n)).write_text(draft[v.card(n)])
            fresh.act()
            fresh.check(n)
        self.assertEqual(v.validate(s.snapshot(fresh.p))[-1]['摘要'], result['拟审摘要'])
