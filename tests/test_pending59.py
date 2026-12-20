"""Read the generated draft before fixtures replace the samples."""
import copy
import json
import unittest

import test_verified as base
from test_verified import stage, v


class WebPending(unittest.TestCase):
    def setUp(self):
        self.run_case = base.RealRun()
        self.addCleanup(self.run_case.doCleanups)
        self.run_case.setUp()

    def test_live_draft_and_mixed_lock(self):
        self.check_mixed(web=True)

    def test_cli_draft_and_mixed_lock(self):
        self.check_mixed(web=False)

    def check_mixed(self, web):
        run = self.run_case
        put = run.put

        def fill(n, **fields):
            if n == 2:
                draft = v.read(stage.snapshot(run.p), v.card(2))["功能"]["F001"]["样本"]
                self.assertEqual(draft["正常"]["输入"], "2")
                self.assertEqual(draft["正常"]["预期"], "20")
                case = draft["异常恢复"]
                for key in ("输入", "预期", "依据等级"):
                    self.assertEqual(case[key], "待核")
                for key in ("依据", "恢复条件", "恢复操作", "恢复输入", "动作事件"):
                    self.assertEqual(case[key], "")
                self.assertIn("默认待核", run.act("status")[0]["异常核对"])
                if not web:
                    self.assertEqual(draft["保存重开"], dict(输入="", 预期="", 依据="", 依据等级="待核"))
                    self.assertIn("重试原任务", run.act("status")[0]["异常核对"])
                second = copy.deepcopy(case)
                case.update(依据="未观察到任务受阻", 恢复条件="取得同一实例受阻和纠正轨迹")
                rows = fields["功能"]
                rows["F001"] = copy.deepcopy(rows["F001"])
                rows["F001"]["样本"]["异常恢复"] = case
                if not web:
                    second.update(rows["F002"]["样本"]["异常恢复"])
                    rows["F002"]["样本"]["异常恢复"] = second
                rows["F002"]["样本"]["异常恢复"]["共用"] = []
            put(n, **fields)

        run.put = fill
        run.prepare_two(web=web, count=2)
        files = stage.snapshot(run.p)
        report = run.act("status")[0]["恢复反查"]
        self.assertEqual(report["待核"], ["F001"])
        self.assertEqual(report["已登记"], ["F002"])
        if not web:
            self.assertEqual(v.development_expected(files)["F001"], {"正常": "20", "保存重开": "30"})
            self.assertNotIn("恢复", v.sample_lock(files, 5)["F001"])
            self.assertIn("恢复", v.sample_lock(files, 5)["F002"])
        for key, field in (("F001", "依据"), ("F001", "恢复条件"), ("F002", "恢复操作")):
            card = v.read(files, v.card(2))
            card["功能"][key]["样本"]["异常恢复"][field] = ""
            with self.assertRaises(ValueError):
                v.contract({**files, v.card(2): json.dumps(card)}, 2)
        self.assertEqual(files, stage.snapshot(run.p))

    def test_other_modes_keep_normal_retry(self):
        run = self.run_case
        run.prepare_two(web=True)
        files = stage.snapshot(run.p)
        for form, mode in (("网页", 1), ("网页", 2), ("命令行", 1), ("命令行", 2), ("桌面", 3), ("移动", 3), ("库", 3), ("接口", 3)):
            with self.subTest(form=form, mode=mode):
                snapshot = dict(files)
                snapshot[v.card(1)] = json.dumps(dict(v.read(files, v.card(1)), 产品形态=form))
                snapshot[v.TARGET] = json.dumps(dict(v.target(files), 恢复核验=mode))
                case = v.template(2, snapshot)["功能"]["F001"]["样本"]["异常恢复"]
                self.assertEqual([case[k] for k in ("恢复操作", "恢复输入", "预期")], ["换算", "2", "20"])

    def test_cli_existing_card_and_legacy(self):
        from test_verified import rae
        run = self.run_case
        run.prepare_two()
        files = stage.snapshot(run.p)
        rae.prepare(run.p, files, [None])
        self.assertEqual(stage.snapshot(run.p), files)
        legacy = dict(files)
        legacy[v.TARGET] = json.dumps(dict(v.target(files), 逐操作=0))
        case = v.template(2, legacy)["功能"]["F001"]["样本"]["异常恢复"]
        self.assertEqual(case, dict(输入="", 预期="", 依据="", 依据等级="待核"))
