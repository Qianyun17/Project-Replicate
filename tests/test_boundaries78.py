import json
import unittest

import test_verified
from test_verified import rae, stage, v
import intake


class TaskView(unittest.TestCase):
    def setUp(self):
        self.run_case = test_verified.RealRun()
        self.addCleanup(self.run_case.doCleanups)
        self.run_case.setUp()

    def status(self):
        before = stage.snapshot(self.run_case.p)
        report, _ = self.run_case.act("status")
        self.assertEqual(stage.snapshot(self.run_case.p), before)
        return report

    def draft(self, actions):
        entries = {f"R{i}": dict(路径="/tool", 行为=a, 输入=a, 预期="结果" + a, 证据="合成")
                   for i, a in enumerate(actions, 1)}
        self.run_case.put(1, 产品形态="命令行", 形态依据="合成", 任务="整段建立；已有时可只查或追加", 入口=entries)

    def test_same_omission_no_inference(self):
        self.draft(["整段建立"])
        first = self.status()
        self.assertIn("已有时", first["任务对照"]["首卡任务"])
        self.assertIn("原委托", first["任务对照"]["登记请求"])
        self.assertEqual(first["有效阶段"], 0)
        self.run_case.act()
        two = v.read(stage.snapshot(self.run_case.p), v.card(2))
        two["功能"]["F001"]["样本"]["保存重开"]["输入"] = "仅在样本出现"
        self.run_case.put(2, 功能=two["功能"], 独立查漏="只查过初始操作", 复查入口=["R1"])
        report = self.status()
        view = report["任务对照"]
        self.assertEqual(report["有效阶段"], 1)
        self.assertEqual(list(view["入口"]), ["R1"])
        self.assertEqual(view["入口"]["R1"]["功能引用"], ["F001"])
        self.assertNotIn("仅在样本出现", str(view))
        self.assertEqual(view["独立查漏"], "只查过初始操作")
        self.assertNotIn(view["独立查漏"], report["操作"] + report["复核命令"])
        self.assertNotIn("任务对照", rae.advance(self.run_case.p, "status", custody=[])[0])

    def test_separate_and_compound(self):
        self.draft(["准备后一次整段提交", "只查", "追加"])
        self.run_case.act()
        report = self.status()
        rows = report["任务对照"]["入口"]
        self.assertEqual([r["功能引用"] for r in rows.values()], [["F001"], ["F002"], ["F003"]])
        self.assertIn("不拆", report["操作追溯"])
        self.assertIn("未填写", report["任务对照"]["独立查漏"])
        self.run_case.put(2, 功能={}, 排除={"R2": {"依据": "另核限制"}}, 复查入口=["R4"])
        view = self.status()["任务对照"]
        self.assertEqual(view["入口"]["R2"]["排除依据"], "另核限制")
        self.assertIn("复查差异", view)

    def test_draft_and_limits(self):
        self.assertNotIn("任务对照", self.status())
        self.draft(["长" * 200] * 13)
        files = stage.snapshot(self.run_case.p)
        files[v.TARGET] = json.dumps(dict(v.target(files), 请求性质="显式摘要", 请求="整段建立；已有时可只查或追加"))
        view = rae.task_view(files, 1)
        self.assertNotIn("首卡任务", view)
        self.assertIn("1.json/入口/R1/预期", view["入口"]["R1"]["预期"])
        self.assertIn("其余待核", view)
        files[v.card(2)] = "{}"
        self.assertIn("对应待核", rae.task_view(files, 2))

    def test_stop_priority(self):
        self.draft(["整段建立"])
        for text in ("用户撤回此任务，停止执行。", "用户暂停本次复刻。"):
            (self.run_case.p / intake.NOTE).write_text(text, encoding="utf8")
            self.assertNotIn("任务对照", self.status())
