import json
import unittest

import test_verified as base
from test_verified import rae, stage, v


class TrialChoice(unittest.TestCase):
    def test_choice_before_fifth_card(self):
        t = base.RealRun()
        t.setUp()
        self.addCleanup(t.doCleanups)
        put = t.put

        def pending(n, **fields):
            if n == 2:
                fields["功能"]["F001"]["样本"]["异常恢复"] = dict(
                    输入="待核", 预期="待核", 依据等级="待核", 依据="无异常记录", 恢复条件="获准后补查")
            put(n, **fields)

        t.put = pending
        t.prepare_two(count=2)
        files = stage.snapshot(t.p)
        self.assertNotIn(v.card(5), files)
        self.assertIn("RAE_FEATURE", t.act("status")[0]["依赖反查"])
        refs = {"F002": ["F001"]}
        plan = rae.trial_choices(files, refs)
        self.assertIn("保存重开", plan["F001"])
        self.assertIn("单撤", plan["F001"])
        self.assertIn("待核", plan["F001"])
        self.assertIn("整批", plan["F002"])
        self.assertEqual(files, stage.snapshot(t.p))

    def test_recovery_and_legacy(self):
        t = base.RealRun()
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.prepare_two()
        files = stage.snapshot(t.p)
        self.assertIn("省略恢复", rae.trial_choices(files, {})["F001"])
        self.assertNotIn("20", str(rae.trial_choices(files, {})))

        legacy = dict(files)
        task = v.target(files)
        task["恢复核验"] = 2
        legacy[v.TARGET] = json.dumps(task)
        self.assertEqual(rae.trial_choices(legacy, {}), {})
