"""Driver guidance only. Exercise real stage transitions without changing their decisions."""
import unittest
from unittest.mock import patch

import test_verified as base
from test_verified import rae, stage


class DriverHints(unittest.TestCase):
    def fixture(self):
        run = base.RealRun()
        run.setUp()
        self.addCleanup(run.doCleanups)
        return run

    def test_cli_transitions(self):
        run = self.fixture()
        seen = {}
        act = run.act

        def record(*args):
            report, ok = act(*args)
            if ok:
                seen[report["有效阶段"]] = report.get("驱动启动")
            return report, ok

        with patch.object(run, "act", record):
            run.finish()
        self.assertEqual({n for n, text in seen.items() if text}, {4, 5, 6})
        for n in (4, 5, 6):
            for term in ("解释器", "执行位", "权限错误", "参数", "工作目录"):
                self.assertIn(term, seen[n])
        self.assertIn("交付入口", seen[6])

    def test_web_and_hold(self):
        run = self.fixture()
        run.prepare(web=True)
        before = stage.snapshot(run.p)
        self.assertNotIn("驱动启动", run.act("status")[0])
        self.assertEqual(before, stage.snapshot(run.p))
        cli = self.fixture()
        cli.prepare()
        self.assertIn("驱动启动", cli.act("status")[0])
        (cli.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        self.assertNotIn("驱动启动", cli.act("status")[0])
