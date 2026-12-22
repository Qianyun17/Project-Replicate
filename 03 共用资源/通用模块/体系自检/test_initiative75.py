"""Check the second-card assignment while every recovery is still unverified."""
import unittest
from pathlib import Path

import test_verified as base
from test_verified import rae, stage, v


class Initiative(unittest.TestCase):
    def test_pending_before_review(self):
        run = base.RealRun()
        self.addCleanup(run.doCleanups)
        run.setUp()
        run.put(1, 产品形态="命令行", 形态依据="合成单位换算", 入口={
            "R1": dict(路径="/units", 行为="换算", 输入="2", 预期="20", 证据="夹具")})
        report, _ = run.act()
        before = stage.snapshot(run.p)
        self.assertNotIn(v.review(2), before)
        features = v.read(before, v.card(2))["功能"]
        self.assertTrue(features)
        for feature in features.values():
            self.assertEqual(feature["样本"]["异常恢复"]["依据等级"], "待核")
        for view in (report, run.act("status")[0]):
            self.assertIn("含待核项", view["下一步"])
            self.assertIn("安全复现", view["操作"])
            self.assertIn("当次响应", view["异常核对"])
            self.assertIn("省略纠正仍重试", view["异常核对"])
            self.assertIn("正常与重开继续", view["操作"])
        self.assertEqual(before, stage.snapshot(run.p))
        guide = Path(rae.ROOT, "02 应用复刻与开发/全流程执行.md").read_text(encoding="utf8")
        self.assertIn("含待核项", guide)
