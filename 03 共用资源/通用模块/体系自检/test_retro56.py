import contextlib
import io
import unittest
from unittest.mock import patch

import test_verified as base
from test_verified import rae, stage, v
import continuity


class ReviewHints(unittest.TestCase):
    def check_form(self, text):
        lines = [line for line in text.splitlines() if line.startswith("待填写")]
        self.assertEqual(len(lines), len(stage.FIELDS))
        hints = [line for line in lines if line.startswith("待填写：")]
        self.assertEqual(len(hints), 2)
        self.assertIn("用户", "".join(hints))
        self.assertIn("组件", "".join(hints))
        for hint in hints:
            body = "\n".join("实证" if line in lines and line != hint else line
                             for line in text.splitlines())
            with self.assertRaisesRegex(ValueError, "无有效内容"):
                stage.doc({stage.REPORT: body}, stage.REPORT, stage.FIELDS)
            stage.doc({stage.REPORT: body.replace(hint, "已核原件")}, stage.REPORT, stage.FIELDS)

    def test_delivery(self):
        forms = []
        reports = []

        class Sample(base.RealRun):
            def check(self, n):
                super().check(n)
                if n == 6:
                    files = stage.snapshot(self.p)
                    self.assertEqual(v.read(files, v.card(7))["复盘"], "")
                    forms.append(files[stage.REPORT])
                    for path in set(v.DOCS) - {stage.REPORT}:
                        self.assertNotIn("待填写：", files[path])
                if n in (6, 7):
                    reports.append(self.act("status")[0])

        run = Sample()
        run.setUp()
        self.addCleanup(run.doCleanups)
        run.finish()
        self.assertEqual(len(reports), 2)
        for report in reports:
            self.assertLess(list(report).index("模板复核"), list(report).index("功能清单"))
            for word in ("F001", "例外", "未知", "中控", "使用证据"):
                self.assertIn(word, report["模板复核"])
        self.check_form(forms[0])

    def test_prepare_only_if_missing(self):
        run = base.RealRun()
        run.setUp()
        self.addCleanup(run.doCleanups)
        path = run.p / stage.REPORT
        with (patch.object(continuity, "brief"), patch.object(continuity, "run"),
              contextlib.redirect_stdout(io.StringIO())):
            continuity.review(run.p.name, True)
            self.check_form(path.read_text(encoding="utf8"))
            path.write_bytes(b"preserved")
            continuity.review(run.p.name, True)
            self.assertEqual(path.read_bytes(), b"preserved")
