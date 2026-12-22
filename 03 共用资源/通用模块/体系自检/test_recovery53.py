"""Recovery prompts cannot change old cards, verdicts, or blind inputs."""
import copy
import json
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

    def test_web_before_lock_and_review(self):
        t = base.RealRun()
        self.addCleanup(t.doCleanups)
        t.setUp()
        put = t.put

        def mix(n, **fields):
            if n == 2:
                hint = t.act("status")[0]["异常核对"]
                for word in ("忽略", "取消", "重开", "同一", "共用", "省略", "待核"):
                    self.assertIn(word, hint)
                for key, row in fields["功能"].items():
                    row["样本"] = copy.deepcopy(row["样本"])
                    case = row["样本"]["异常恢复"]
                    if key == "F003":
                        row["样本"]["异常恢复"] = dict(
                            输入="待核", 预期="待核", 依据等级="待核", 依据="缺触发", 恢复条件="补原版轨迹")
                    else:
                        case["共用"] = ["F001", "F002"]
                        if key == "F001":
                            case.update(前置="20", 触发后="20", 原版读回=[{"换算读数": "20"}] * 3)
            put(n, **fields)

        t.put = mix
        t.prepare_two(web=True, count=3)
        before = stage.snapshot(t.p)
        report = t.act("status")[0]
        review = report["恢复反查"]
        self.assertLess(list(report).index("恢复反查"), list(report).index("功能清单"))
        self.assertEqual(review["已登记"], ["F001", "F002"])
        self.assertEqual(review["待核"], ["F003"])
        self.assertIn("退回", review["审阅"])
        self.assertEqual(before, stage.snapshot(t.p))
        (t.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        self.assertNotIn("恢复反查", t.act("status")[0])

    def test_web_fifth(self):
        t = base.RealRun()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.prepare(web=True)
        self.assertIn("恢复反查", t.act("status")[0])
        files = stage.snapshot(t.p)
        task = rae.v.target(files)
        task["恢复核验"] = 2
        files[rae.v.TARGET] = json.dumps(task)
        report = {}
        rae.recovery_review(files, report)
        self.assertEqual(report, {})

    def test_blind_instructions_only(self):
        row = dict(id="A", binding="b", case="正常", input="opaque")
        for case in ["正常", "异常恢复"]:
            packet = blind.packet([dict(row, case=case)], [])
            self.assertEqual(packet["rows"], [dict(row, case=case)])
            for role in ["reviewer", "operator"]:
                self.assertEqual("同一实例" in packet[role], case == "异常恢复")
                self.assertNotIn("opaque", packet[role])
