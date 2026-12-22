"""The unit of recovery is the submitted task, even when it contains several steps."""
import json
import unittest

import test_verified as base
from test_verified import rae, stage, v


class Submission(unittest.TestCase):
    def test_entry_and_review(self):
        run = base.RealRun()
        self.addCleanup(run.doCleanups)
        run.setUp()
        files = stage.snapshot(run.p)

        def guide(form, mode=3):
            f = dict(files)
            f[v.TARGET] = json.dumps(dict(v.target(files), 恢复核验=mode))
            f[v.card(1)] = json.dumps(dict(v.read(files, v.card(1)), 产品形态=form))
            return rae.guide(f, [], {"下一步": "填首卡", "有效阶段": 0, "状态": "未完成"}, "Units")["操作追溯"]

        for form in ("未核定", "命令行"):
            self.assertIn("一次提交", guide(form))
            self.assertIn("另次重开", guide(form))
        self.assertNotIn("一次提交", guide("网页"))
        self.assertNotIn("一次提交", guide("命令行", 1))
        data = "setup\n  run  "
        run.put(1, 产品形态="命令行", 形态依据="合成", 入口={
            "R1": dict(路径="/units", 行为="换算", 输入=data, 预期="20", 证据="夹具")})
        report, _ = run.act()
        self.assertIn("首卡定稿", report["操作"])
        self.assertIn("共用前置", report["异常核对"])
        self.assertIn("只补缺口", report["操作"])
        rows = v.read(stage.snapshot(run.p), v.card(2))["功能"]
        self.assertEqual([x["样本"]["正常"]["输入"] for x in rows.values()], [data])
