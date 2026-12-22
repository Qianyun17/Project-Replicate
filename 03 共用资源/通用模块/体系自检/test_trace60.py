"""Web advice stays separate from measurements and blind inputs."""
import unittest

import test_verified as base
from test_verified import rae, stage
import blind


class TraceGuidance(unittest.TestCase):
    def test_before_lock(self):
        run = base.RealRun()
        run.setUp()
        self.addCleanup(run.doCleanups)
        for form in ("未核定", "命令行", "网页"):
            run.put(1, 产品形态=form)
            before = stage.snapshot(run.p)
            hint = run.act("status")[0]["触发核对"]
            self.assertEqual("锁前" in hint, form == "网页")
            self.assertEqual(stage.snapshot(run.p), before)
        self.assertIn("实际间隔", hint)
        (run.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        self.assertNotIn("触发核对", run.act("status")[0])

    def test_navigation(self):
        run = base.RealRun()
        run.setUp()
        self.addCleanup(run.doCleanups)
        run.prepare(web=True)
        result = run.act("status")[0]
        self.assertIn("可见结果", result["导航要求"])
        self.assertIn("刷新", result["导航要求"])
        self.assertIn("失焦", result["触发核对"])

    def test_roles(self):
        rows = [dict(id="A", binding="b", case="正常", input=" a ")]
        web = blind.packet(rows, [], web=True)
        self.assertEqual(rows, web["rows"])
        for role in ("operator", "reviewer"):
            self.assertNotIn("锁前", web[role])
            for term in ("编辑中", "Shift+Tab", "松开", "失焦", "重开", "后退"):
                self.assertIn(term, web[role])
            self.assertNotIn("Shift+Tab", blind.packet(rows, [])[role])
