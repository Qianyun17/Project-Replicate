"""Recovery prompts cannot change old cards, verdicts, or blind inputs."""
import copy
import unittest
import test_verified as base
from test_verified import rae, stage
import blind


class RecoveryReview(unittest.TestCase):
    def test_declared_and_pending(self):
        t = base.RealRun()
        self.addCleanup(t.doCleanups)
        t.setUp()
        put = t.put

        def mix(n, **fields):
            if n == 2:
                self.assertIn("正常边界", t.act("status")[0]["异常核对"])
                fields["功能"]["F001"] = copy.deepcopy(fields["功能"]["F001"])
                fields["功能"]["F002"]["样本"]["异常恢复"]["共用"] = []
                fields["功能"]["F001"]["样本"]["异常恢复"] = dict(
                    输入="待核", 预期="待核", 依据等级="待核", 依据="无异常记录", 恢复条件="核原始依据")
            put(n, **fields)

        t.put = mix
        t.prepare_two(count=2)
        before = stage.snapshot(t.p)
        check = t.act("status")[0]["恢复反查"]
        self.assertEqual(check["已登记"], ["F002"])
        self.assertEqual(check["待核"], ["F001"])
        self.assertIn("原任务", check["审阅"])
        self.assertEqual(before, stage.snapshot(t.p))
        (t.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        self.assertNotIn("恢复反查", t.act("status")[0])

    def test_web_unchanged(self):
        t = base.RealRun()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.prepare_two(web=True)
        self.assertNotIn("恢复反查", t.act("status")[0])

    def test_blind_instructions_only(self):
        row = dict(id="A", binding="b", case="正常", input="opaque")
        for case in ["正常", "异常恢复"]:
            packet = blind.packet([dict(row, case=case)], [])
            self.assertEqual(packet["rows"], [dict(row, case=case)])
            for role in ["reviewer", "operator"]:
                self.assertEqual("同一实例" in packet[role], case == "异常恢复")
                self.assertNotIn("opaque", packet[role])
