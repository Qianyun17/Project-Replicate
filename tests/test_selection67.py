"""Selection advice precedes the first lock and does not change the blind packet."""
import time
import unittest

import test_partial40 as partial
import test_verified as base
from test_verified import rae, stage


class Selection(unittest.TestCase):
    def test_before_partial_lock(self):
        case = partial.Trial()
        case.setUp()
        self.addCleanup(case.doCleanups)
        trial = case.run_one()
        guide = rae.trial_result(trial)['分项交接']['下一步']
        self.assertLess(guide.index('首次选样'), guide.index('controller.run'))
        self.assertIn('保留已有预留', guide)
        plan = dict(case.plan, case='新样本', input='007', expected='70')
        pin = stage.digest(trial)
        args = dict(trial=trial, current_trial=lambda: pin)
        case.batch.prepare(stage.digest([]), case.actors, [plan], **args)
        head = stage.digest(case.events)
        record = dict(binding=case.binding, actors=case.actors, ordered_ids=[plan['id']],
                      head=head, trials={plan['id']: pin}, not_before=1, expires=int(time.time())+60,
                      withdrawn=False, blind_checked=True, state=dict(operator='未发送', reviewer='未发送'))

        def packet():
            return case.batch.blind_packet(head, case.actors, trusted_read=lambda: record)

        row, = packet()['rows']
        self.assertEqual(set(row), {'id', 'binding', 'case', 'input'})
        self.assertEqual(row['input'], '007')
        with self.assertRaisesRegex(ValueError, '禁止重派'):
            case.batch.prepare(head, case.actors, [dict(plan, id='L2')], **args)
        record['state']['operator'] = '未知'
        with self.assertRaisesRegex(ValueError, '不重派'):
            packet()
        self.assertEqual(stage.digest(case.events), head)

    def test_whole_and_withdrawal(self):
        task = base.RealRun()
        task.setUp()
        self.addCleanup(task.doCleanups)
        partial.prepare(task)
        code = task.p / stage.CODE
        (code / 'second.py').write_bytes((code / 'app.py').read_bytes())
        for action in ('run', 'next'):
            report, ok = task.act(action)
            self.assertTrue(ok)
            self.assertEqual(report['有效阶段'], 5)
            for word in ('首次选样', '未参与实现', '两种解释', '观察点', '原版依据', '不重派'):
                self.assertIn(word, report['操作'])
        (task.p / rae.intake.NOTE).write_text('用户撤回此任务。', encoding='utf-8')
        held, ok = task.act('status')
        self.assertFalse(ok)
        self.assertTrue(held['停撤待核'])
        self.assertNotIn('首次选样', str(held))

    def test_selection_and_authorized_replacement_share_one_rule(self):
        from pathlib import Path
        guide = rae.SAMPLE_SELECTION
        doc = Path(rae.__file__).parent / '02 应用复刻与开发/全流程执行.md'
        self.assertIn(guide, doc.read_text(encoding='utf-8'))
        for word in ('逐动作', '已撤且获准换锁', '开发、退修和派收', '只算回归',
                     '未命中不证明未见', '受托核原版和合法预锁本身不算曝光',
                     '主控兼任实现', '六卡已锁不改', '只作旁证'):
            self.assertIn(word, guide)
