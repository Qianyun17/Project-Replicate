import unittest

import test_verified as base
from test_verified import rae, stage, v


class DependencyReview(unittest.TestCase):
    def test_declared_only(self):
        def row(*paths):
            return {"实现位置": "\n".join(stage.CODE + p for p in paths)}

        task = {"实现位置核验": 1}
        rows = dict(F001=row("a.py", "共 用.py", "c.py"), F002=row("共 用.py", "a.py"),
                    F003=row("c.py"), F004=row("dir/a.py"))
        self.assertEqual(rae.entry_references(task, rows),
                         dict(F001=["F002"], F002=["F001"], F003=["F001"]))
        rows["F001"] = row("a.py")
        rows["F002"] = row("共 用.py")
        self.assertEqual(rae.entry_references(task, rows), {})
        self.assertIn("不证明独占", rae.DEPENDENCY_REVIEW)
        rows["F003"] = row("a.py")
        self.assertEqual(rae.entry_references(task, rows), dict(F001=["F003"], F003=["F001"]))

    def test_stage_and_withdrawal(self):
        t = base.RealRun()
        self.addCleanup(t.doCleanups)
        t.setUp()
        self.assertNotIn("依赖反查", t.act("status")[0])
        t.prepare_two()
        before = stage.snapshot(t.p)
        self.assertIn("逐样本", t.act("status")[0]["依赖反查"])
        self.assertEqual(before, stage.snapshot(t.p))
        (t.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        self.assertNotIn("依赖反查", t.act("status")[0])

    def test_after_probe(self):
        t = base.RealRun()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.prepare()
        self.assertIn("正式开发后", t.act("status")[0]["依赖反查"])
