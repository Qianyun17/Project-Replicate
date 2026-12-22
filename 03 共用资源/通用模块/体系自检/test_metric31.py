import unittest
import test_verified as base
from test_verified import stage, v


class Metrics(unittest.TestCase):
    def test_locked_declaration(self):
        class Example(base.RealRun):
            def put(self, n, **updates):
                if n == 2:
                    updates['功能']['F001'].update(方式='复用', 模板='单位换算组件', 模板版本='1.0', 人工次数=0)
                super().put(n, **updates)

        run = Example()
        run.setUp()
        self.addCleanup(run.doCleanups)
        run.finish()
        files = stage.snapshot(run.p)
        self.assertEqual(v.read(files, stage.DATA)['F001']['模板'], '')
        report, ok = run.act('status')
        self.assertTrue(ok)
        self.assertEqual(report['模板统计']['计入'], ['F001'])
        self.assertEqual(report['独核累计']['已核'], 0)
        self.assertEqual(files, stage.snapshot(run.p))
        self.assertEqual(stage.transition({}, files), 7)
        (run.p / stage.TEST).unlink()
        self.assertNotIn('计入', run.act('status')[0]['模板统计'])

    def test_declaration_boundaries(self):
        class Example(base.RealRun):
            def put(self, n, **updates):
                if n == 2:
                    updates['功能']['F001'].update(方式='配置', 模板='计量组件', 模板版本='1.0', 人工次数=0)
                    updates['功能']['F001'].update(delta)
                super().put(n, **updates)

        for delta, hits, pending in [
            ({}, 1, 0), (dict(方式='自研'), 0, 0), (dict(人工次数=None), 0, 1),
            (dict(人工次数=1), 0, 0), (dict(人工='待审批'), 0, 1),
            (dict(模板='待填写'), 0, 1), (dict(模板版本='main'), 0, 1),
            (dict(模板版本='待核：版本'), 0, 1)
        ]:
            with self.subTest(delta=delta):
                run = Example()
                run.setUp()
                try:
                    run.finish()
                    result = run.act('status')[0]['模板统计']
                    self.assertEqual((len(result['计入']), len(result['待核']), result['总数']), (hits, pending, 1))
                    self.assertIn(f'{hits}/1', result['统计'])
                finally:
                    run.doCleanups()
