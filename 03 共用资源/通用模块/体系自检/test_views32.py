import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import test_verified as base
import coordination
import continuity
import project
from test_verified import stage, v


class GeneratedViews(unittest.TestCase):
    def test_same_evidence(self):
        class Example(base.RealRun):
            def put(self, n, **kw):
                if n == 2:
                    kw["功能"]["F001"].update(方式="配置", 模板="计量组件", 模板版本="2.0", 人工次数=count)
                super().put(n, **kw)

            def check(self, n):
                super().check(n)
                if n >= 5:
                    self.compare(n)

            def compare(self, n):
                before = stage.snapshot(self.p)
                stats = self.act("status")[0]["模板统计"]
                for path in [self.p/project.STATUS, self.p/"03 功能开发/功能卡.md",
                             self.p/coordination.IMPROVE, Path(project.BOARD)]:
                    text = path.read_text(encoding="utf8")
                    if n < 6:
                        self.assertIn("未统计", text)
                    else:
                        self.assertIn(stats["统计"], text)
                        self.assertNotIn("人工 None", text)
                        if count is None:
                            self.assertIn("待核", text)
                            self.assertNotIn("0.00%", text)
                        else:
                            self.assertIn("1/1", text)
                            self.assertNotIn("核对模块与实测记录", text)
                self.assertEqual(before, stage.snapshot(self.p))

        for count in (0, None):
            with self.subTest(count=count):
                run = Example()
                run.setUp()
                try:
                    run.finish()
                    before = stage.snapshot(run.p)
                    for path in [run.p/project.STATUS, run.p/"03 功能开发/功能卡.md",
                                 run.p/coordination.IMPROVE, Path(project.BOARD)]:
                        path.write_text("旧展示\n", encoding="utf8")
                    with redirect_stdout(StringIO()):
                        project.run("refresh", "Units")
                    run.compare(7)
                    stream = StringIO()
                    with redirect_stdout(stream), patch.object(continuity, "brief"), patch.object(continuity, "run"):
                        continuity.review("Units")
                    stats = run.act("status")[0]["模板统计"]
                    self.assertGreaterEqual(stream.getvalue().count(stats["统计"]), 2)
                    self.assertNotIn("人工 None", stream.getvalue())
                    self.assertEqual(before, stage.snapshot(run.p))
                    self.assertEqual(len(v.validate(before)), 7)
                finally:
                    run.doCleanups()
