import unittest

import test_partial40 as partial
from test_partial40 import rae, s


def check_display(test, report, purpose, command):
    test.assertIn('顶层操作', report['下一步'])
    test.assertIn(purpose, report['下一步'])
    test.assertLess(list(report).index('下一步'), list(report).index('复核命令'))
    test.assertIn(command, report['操作'])
    test.assertEqual(rae.dump(report).decode().count(command), 1)


class FinalPlan(unittest.TestCase):
    def test_review_before_next(self):
        task = partial.base.RealRun()
        task.setUp()
        self.addCleanup(task.doCleanups)
        task.prepare_two(count=2)
        report, _ = task.act()
        check_display(self, report, '定稿', 'design Units')
        for word in ('初案', '独立', '原生回件', '摘要', '裁决'):
            self.assertIn(word, report['操作'])
        (task.p / rae.intake.NOTE).write_text('用户暂停本次复刻。', encoding='utf-8')
        stopped, ok = task.act('status')
        self.assertFalse(ok)
        self.assertNotIn('design Units', str(stopped))


class Handoff(unittest.TestCase):
    def setUp(self):
        case = self.case = partial.Trial()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.task = case.t
        trial = case.run_one()
        case.batch.prepare(s.digest([]), case.actors, [case.plan],
                           trial=trial, current_trial=lambda: s.digest(trial))
        self.head = s.digest(case.events)
        code = case.t.p / s.CODE
        (code / 'second.py').write_bytes((code / 'app.py').read_bytes())

    def test_mixed_actions(self):
        for action in ('run', 'next'):
            report, ok = self.task.act(action)
            self.assertTrue(ok)
            self.assertEqual(report['有效阶段'], 5)
            self.assertLess(list(report).index('下一步'), list(report).index('功能清单'))
            step = report['下一步']
            check_display(self, report, '派收', 'resume Units')
            self.assertIn('按功能号和动作', report['操作'])
            for word in ('原委托', '在办', '不重派', '已核未派', '受托主控', '双角色', '待核', '无冲突'):
                self.assertIn(word, report['操作'])
            for word in ('核实请求', '交接末行', 'controller.run', '占位', '收件', '查账'):
                self.assertIn(word, report['操作'])
            self.assertTrue(step.endswith(report['当前检查']))
            self.assertEqual(str(report).count('首次选样'), 1)
        rows = rae.v.independent_progress(self.case.batch.snapshot(), self.case.events)
        self.assertEqual(rows['F001']['在办'], {'正常':'L1'})
        self.assertFalse(rows['F002']['在办'])
        self.assertEqual(self.head, s.digest(self.case.events))

    def test_retry_and_stop(self):
        self.task.act('run')
        sample = dict(输入='5', 预期='50', 依据='新例', 依据等级='实测', 触发='点换算按钮')
        self.task.put(6, 新样本=dict(F001=sample, F002=sample), 界面对照={})
        self.task.script(6, 'print({})')
        failed, ok = self.task.act('run')
        self.assertFalse(ok)
        self.assertIn('不重派', failed['操作'])
        self.assertIn('派收', failed['下一步'])
        self.assertIn('第 6 阶段未通过', failed['下一步'])
        self.assertIn('--fix', failed['复核命令'])
        self.assertNotIn('按功能号和动作', self.task.act('status')[0]['下一步'])
        (self.task.p / rae.intake.NOTE).write_text('用户撤回此任务。', encoding='utf-8')
        held, ok = self.task.act('status')
        self.assertFalse(ok)
        self.assertTrue(held['停撤待核'])
        self.assertNotIn('按功能号和动作', str(held))
        (self.task.p / s.HOLD).write_text('暂停', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '暂停'):
            self.task.act('next')
        self.assertEqual(self.head, s.digest(self.case.events))
