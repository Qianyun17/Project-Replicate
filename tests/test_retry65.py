"""Read the handoff between the first and second approvals."""
import unittest

import test_verified as base
from test_verified import rae, stage, v


class BeforeLock(unittest.TestCase):
    def test_first_handoff(self):
        run = base.RealRun()
        self.addCleanup(run.doCleanups)
        run.setUp()
        act = run.act

        def inspect(action="next", fix=""):
            result, ok = act(action, fix)
            if result["有效阶段"] == 1:
                before = stage.snapshot(run.p)
                self.assertNotIn(v.review(2), before)
                for report in (result, act("status")[0]):
                    self.assertIn("独立 Codex", report["下一步"])
                    self.assertIn("锁定前", report["下一步"])
                    self.assertIn("省略纠正", report["异常核对"])
                    self.assertIn("仍重试", report["异常核对"])
                    self.assertIn("待核", report["操作"])
                    self.assertIn("next", report["复核命令"])
                self.assertEqual(before, stage.snapshot(run.p))
                note = run.p / rae.intake.NOTE
                note.write_text("用户暂停本次复刻。", encoding="utf8")
                stopped = act("status")[0]
                self.assertEqual(stopped["复核命令"], "")
                self.assertNotIn("独立 Codex", stopped["下一步"])
                note.unlink()
            return result, ok

        run.act = inspect
        run.prepare_two()
        self.assertEqual(act("status")[0]["有效阶段"], 2)
