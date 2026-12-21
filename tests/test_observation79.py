"""Keep process-level evidence separate from observations during a session."""
import json
import unittest

import test_verified as base
from test_verified import rae, stage, v


class Reading(unittest.TestCase):
    def test_first_and_second_card(self):
        run = base.RealRun()
        self.addCleanup(run.doCleanups)
        run.setUp()
        files = stage.snapshot(run.p)

        def guide(form, mode=3, per_action=True):
            f = dict(files)
            f[v.TARGET] = json.dumps(dict(v.target(files), 恢复核验=mode, 逐操作=per_action))
            f[v.card(1)] = json.dumps(dict(v.read(files, v.card(1)), 产品形态=form))
            view = rae.guide(f, [], {"下一步": "填首卡", "有效阶段": 0, "状态": "未完成"}, "Units")
            return view.get("操作追溯", "")

        for form in ("未核定", "命令行"):
            for term in ("「预期」只填", "连续三读", "不拼说明", "本次诊断", "完整双流与退出码", "指定整段终态", "仅恢复待核"):
                self.assertIn(term, guide(form))
        for text in (guide("网页"), guide("命令行", 1), guide("命令行", 3, False)):
            self.assertNotIn("连续三读", text)

        run.put(1, 产品形态="命令行", 形态依据="合成会话", 入口={
            "R1": dict(路径="/units", 行为="拒绝负数", 输入="-2", 预期="negative", 证据="夹具")})
        view, _ = run.act()
        for result in (view, run.act("status")[0]):
            for term in ("原样重试", "拒绝原因", "不算写入成功", "省略纠正仍重试"):
                self.assertIn(term, result["异常核对"])
        rows = v.read(stage.snapshot(run.p), v.card(2))["功能"]
        samples, = [r["样本"] for r in rows.values()]
        self.assertEqual(samples["正常"]["预期"], "negative")
        self.assertEqual(samples["异常恢复"]["依据等级"], "待核")
