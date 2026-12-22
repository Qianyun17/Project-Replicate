"""Status may explain an observed streak but never authorize a retry."""
import json
import unittest
import test_verified as base
import rae

v, s = rae.v, rae.s


class Route(unittest.TestCase):
    setUp = base.RealRun.setUp
    act = base.RealRun.act
    put = base.RealRun.put
    check = base.RealRun.check
    script = base.RealRun.script
    prepare_two = base.RealRun.prepare_two

    def ready(self):
        features = self.prepare_two()
        row = {k: "test " + k for k in v.spec.DESIGN}
        row.update(实现位置=s.CODE + "app.py", 规划说明="")
        self.put(3, 方案={key: dict(row) for key in features}, 裁决="通过")
        self.act()
        self.check(3)
        self.put(4, 探针={"F001": dict(输入="7", 预期="70")})

    def twice(self):
        self.ready()
        self.script(4, "print({'F001':str(7*9)})")
        self.assertFalse(self.act("run")[1])
        self.assertNotIn("连续失败", self.act("status")[0])
        self.script(4, "k=9\nprint({'F001':str(7*k)})")
        self.assertFalse(self.act("run", "因子提为变量，原样复测")[1])

    def test_repeat_and_recovery(self):
        self.twice()
        before = s.snapshot(self.p)
        out = self.act("status")[0]
        self.assertEqual(out["有效阶段"], 3)
        self.assertEqual(out["连续失败"], 2)
        self.assertEqual(out["验收范围"]["功能数"], len(out["功能清单"]))
        self.assertEqual(out["验收范围"]["二卡摘要"], s.digest(v.read(before, v.card(2))))
        self.assertIn("不归因产品", out["失败交回"]["下一步"])
        self.assertIn("换方案", out["下一步"])
        self.assertIn("中控核授权", out["下一步"])
        self.assertIn("送达不明不重派", out["下一步"])
        self.assertEqual(s.snapshot(self.p), before)
        with self.assertRaisesRegex(ValueError, "执行依据未变"):
            self.act("run", "未变输入")
        self.script(4, "print({'F001':str(sum([7]*10))})")
        self.assertTrue(self.act("run", "改逐项累加，复核原输入")[1])
        self.check(4)
        self.assertNotIn("连续失败", self.act("status")[0])
        self.assertEqual(v.read(self.old, v.history(4))[:2], v.read(before, v.history(4)))

    def test_invalid_and_reset(self):
        self.twice()
        before = s.snapshot(self.p)
        history = v.history(4)
        first, last = v.read(before, history)
        def changed(*rows):
            files = {**before, history: json.dumps(rows, ensure_ascii=False)}
            return rae.advance(self.p, "status", status_files=files)[0]
        for change in (dict(复测自=""), dict(通过=0), dict(修复=""), dict(执行依据=first["执行依据"]),
                       dict(版本="stale"), dict(日志摘要="bad")):
            with self.subTest(change=change):
                out = changed(first, {**last, **change})
                self.assertNotIn("连续失败", out)
                self.assertIn("待核", out["复测记录"])
        for field in ("实得", "撤除成品", "时间", "样本锁", "修复", "日志摘要"):
            with self.subTest(missing=field):
                out = changed(first, {k: v for k, v in last.items() if k != field})
                self.assertNotIn("连续失败", out)
                self.assertIn("待核", out["复测记录"])
        self.assertEqual(changed(first, dict(last, 实得=None, 退出码=1))["连续失败"], 2)
        for raw in ("{", "null", "[]", '[{"通过": false}, null]'):
            files = {**before, history: raw}
            out = rae.advance(self.p, "status", status_files=files)[0]
            self.assertNotIn("连续失败", out)
            self.assertIn("待核", out["复测记录"])
        for marker in [dict(first, 通过=True), dict(first, 退出码=None, 撤除成品="未运行")]:
            out = changed(marker, dict(last, 复测自=s.digest(marker)))
            self.assertNotIn("连续失败", out)
        out = changed(first, dict(last, 实得={"F001":"different"}, 退出码=1))
        self.assertEqual(out["连续失败"], 2)
        self.assertEqual(s.snapshot(self.p), before)

    def test_withdrawal_first(self):
        self.twice()
        (self.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
        out = self.act("status")[0]
        self.assertTrue(out["停撤待核"])
        self.assertNotIn("验收范围", out)
        self.assertNotIn("连续失败", out)
        self.assertNotIn("换方案", out["下一步"])
