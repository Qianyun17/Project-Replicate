"""A repair can append to the evidence file without erasing a failed attempt."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_route38 as route
import test_verified as base
import issue_workflow as issues
import rae

v, s = rae.v, rae.s


class FailureTrace(unittest.TestCase):
    setUp = base.RealRun.setUp
    act = base.RealRun.act
    put = base.RealRun.put
    check = base.RealRun.check
    script = base.RealRun.script
    prepare_two = base.RealRun.prepare_two
    prepare = base.RealRun.prepare
    ready = route.Route.ready
    twice = route.Route.twice

    def report(self):
        return self.act("status")[0]["失败登记核对"]

    def add(self, text, n=4, name="Units"):
        path = (self.p / v.history(n)).as_posix()
        return issues.record(Path.cwd(), name, "检查失败", text, [path])["id"]

    def test_old_path(self):
        self.twice()
        self.assertIn("待核", self.report()["问题库"])
        issue = self.add("旧登记")
        self.script(4, "print({'F001':'70'})")
        out, ok = self.act("run", "修复夹具并重测")
        self.assertTrue(ok)
        self.assertFalse(out["本机问题"][0]["evidence_current"])
        before = s.snapshot(self.p)
        first, second = out["失败登记核对"]["记录"]
        self.assertNotEqual(first["标记"], second["标记"])
        for item in (first, second):
            self.assertEqual(item["同路径候选"], [issue])
            self.assertEqual(item["标记命中"], [])
        tag = first["标记"]
        self.add(tag, name="Other")
        other = self.add("引用 " + tag)
        root = Path.cwd()
        evidence = [(self.p / v.history(4)).as_posix()]
        for rev, state in enumerate(("open", "fixed", "verified", "closed"), 1):
            note = tag + "\n" + tag if rev == 1 else "已核"
            issues.transition(root, issue, rev, state, note, evidence)
        db = root / ".local/issue-workflow/issues.db"
        saved = db.read_bytes()
        rows = self.report()["记录"]
        self.assertEqual(rows[0]["标记命中"], [issue])
        self.assertEqual(rows[0]["同路径候选"], [other])
        self.assertEqual(rows[1]["标记命中"], [])
        self.assertEqual(self.report()["记录"], rows)
        self.assertEqual(db.read_bytes(), saved)
        self.assertEqual(before, s.snapshot(self.p))
        third = self.add(tag)
        self.assertEqual(self.report()["记录"][0]["标记命中"], sorted([issue, third]))
        self.assertEqual(issues.status(root, "Units")[0]["state"], "closed")

    def test_late_read_and_damage(self):
        base.RealRun.finish(self)
        with issues.connect(Path.cwd()):
            pass
        original = s.snapshot(self.p)
        status = self.act("status")[0]
        self.assertEqual(status["有效阶段"], 7)
        item, = status["失败登记核对"]["记录"]
        self.assertEqual(item["阶段"], 5)
        self.assertEqual(item["标记命中"], [])
        for n in (4, 6, 7):
            path = v.history(n)
            bad = dict(v.read(original, path)[0], 通过=False, 复测自="bad")
            f = {**original, path: json.dumps([bad])}
            report = rae.intake.failure_check(Path.cwd(), "Units", f, [])
            self.assertEqual(report["待核阶段"], [n])
            self.assertEqual(report["记录"], [item])
        self.assertEqual(original, s.snapshot(self.p))

    def test_early_and_interrupted(self):
        self.ready()
        self.script(4, "print({})")
        app = self.p / s.CODE / "app.py"
        app.write_text("pass")
        out, ok = self.act("run")
        self.assertFalse(ok)
        self.assertEqual(out["失败登记核对"]["未运行"], [[4, 1]])
        app.unlink()
        self.script(4, "print({'F001':'63'})")
        with patch.object(rae, "render", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.act("run", "移出提前实现")
        self.assertEqual(self.report()["记录"][0]["轮次"], 2)
        f = s.snapshot(self.p)
        rows = v.read(f, v.history(4))
        rows[-1]["撤除成品"] = "未运行"
        f[v.history(4)] = json.dumps(rows)
        self.assertEqual(rae.intake.failure_check(Path.cwd(), "Units", f, [])["待核阶段"], [4])

    def test_database_change(self):
        self.twice()
        root = Path.cwd()
        first = self.add("old")
        before = self.act("status")[0]["本机问题"]
        self.add("new")
        def check():
            result = rae.intake.failure_check(root, "Units", s.snapshot(self.p), before)
            self.assertIn("待核", result["问题库"])
            self.assertNotIn("标记命中", result["记录"][0])
        check()
        before = self.act("status")[0]["本机问题"]
        with issues.connect(root) as db:
            db.execute("BEGIN EXCLUSIVE")
            check()
        with issues.connect(root) as db:
            db.execute("UPDATE events SET revision=2 WHERE issue=?", (first,))
        check()

    def test_independent_stages(self):
        base.RealRun.finish(self)
        f = s.snapshot(self.p)
        for n in v.SCRIPTS:
            row = v.read(f, v.history(n))[0]
            f[v.history(n)] = json.dumps([dict(row, 通过=False, 退出码=0, 实得=None)])
        result = rae.intake.failure_check(Path.cwd(), "Units", f, [])
        self.assertEqual([r["阶段"] for r in result["记录"]], [4, 5, 6, 7])
        for field in ("执行依据", "样本锁", "时间", "修复"):
            damaged = v.read(f, v.history(4))[0]
            del damaged[field]
            broken = {**f, v.history(4): json.dumps([damaged])}
            result = rae.intake.failure_check(Path.cwd(), "Units", broken, [])
            self.assertEqual(result["待核阶段"], [4])
            self.assertEqual([r["阶段"] for r in result["记录"]], [5, 6, 7])

    def test_withdrawal(self):
        self.twice()
        (self.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        out = self.act("status")[0]
        self.assertTrue(out["停撤待核"])
        self.assertEqual(out["复核命令"], "")
        self.assertNotIn("连续失败", out)
