import unittest
from unittest.mock import patch

import test_verified as base
from test_verified import stage, v
import coordination


class Declaration(unittest.TestCase):
    def test_claim_is_not_adoption(self):
        class Example(base.RealRun):
            def put(self, n, **updates):
                if n == 2:
                    updates['功能']['F001'].update(方式='配置', 模板='未用组件', 模板版本='2.0', 人工次数=0)
                super().put(n, **updates)

            def act(self, action='next', fix=''):
                report, ok = super().act(action, fix)
                if report['有效阶段'] in (2, 6, 7):
                    prompts[report['有效阶段']] = report.get('模板复核', '')
                return report, ok

        prompts = {}
        run = Example()
        run.setUp()
        self.addCleanup(run.doCleanups)
        run.finish()
        files = stage.snapshot(run.p)
        report = run.act('status')[0]
        stats = report['模板统计']
        self.assertEqual(stats['计入'], ['F001'])
        self.assertIn('声明', stats['统计'])
        self.assertNotIn('有据下限', stats['口径'])
        self.assertIn('不证明实际采用', stats['口径'])
        self.assertIn('改选', prompts[2])
        for n in (6, 7):
            self.assertIn('人工增量', prompts[n])
        self.assertEqual(stage.snapshot(run.p), files)
        self.assertEqual(stage.transition({}, files), 7)
        with patch('intake.withdrawal', return_value=True):
            self.assertNotIn('模板复核', run.act('status')[0])

    def test_pending_explanations(self):
        row = dict(方式='复用', 人工='', 人工次数=0, 开发='完成', 验收='通过', 证据='实测')
        report = dict(有效阶段=7, 原版未覆盖=[], 界面未覆盖=[], 范围待核=[])
        for delta, gaps, reason in [
            (dict(人工次数=None), {}, '次数'),
            (dict(人工次数=2, 人工='待定'), {}, '人工待办'),
            (dict(人工次数=2), dict(原版未覆盖=['F001']), '原版'),
            (dict(模板='无'), {}, '模板'),
            (dict(模板版本='main'), {}, '版本'),
            ({}, dict(异常恢复核对={'待核':['F001']}), '恢复'),
            ({}, dict(范围待核=[{'入口':'R1'}]), '范围'),
            ({}, dict(界面未覆盖=['F001']), '界面'),
        ]:
            entry = dict(入口='R1', 模板='组件', 模板版本='1.0', 人工次数=0) | delta
            with self.subTest(delta=delta, gaps=gaps), patch.object(
                v, 'read', side_effect=[{'F001':row.copy()}, {'功能':{'F001':entry}}]
            ):
                stats = v.template_stats({}, report | gaps)
                self.assertEqual(stats['待核'], ['F001'])
                self.assertIn(reason, stats['待核原因']['F001'])
                self.assertNotIn('%', stats['统计'])
        self.assertNotIn('第二卡', coordination.metrics({'F001':row}))
