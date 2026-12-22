import json
import unittest

import test_verified as tv

s, v, rae = tv.stage, tv.v, tv.rae
RAW = dict(用途="换算 ", 输入=" 2", 输出="20\r\n", 验法="核对\t")


class OriginalText(unittest.TestCase):
    def fixture(self, legacy=False, reason=False):
        class Scenario(tv.RealRun):
            def put(self, n, **updates):
                if n == 2:
                    updates["功能"]["F001"].update(RAW)
                if n == 3 and reason:
                    updates["方案"]["F001"]["变更依据"] = "历史展示去尾"
                super().put(n, **updates)

        t = Scenario()
        self.addCleanup(t.doCleanups)
        t.setUp()
        if legacy:
            target = v.read(s.snapshot(t.p), v.TARGET)
            target.pop("清单原文", None)
            rae.write(t.p / v.TARGET, target)
        return t

    def test_exact_and_historical(self):
        for legacy in (False, True):
            t = self.fixture(legacy, legacy)
            t.finish()
            files = s.snapshot(t.p)
            self.assertEqual(len(v.validate(files)), 7)
            rows = v.read(files, s.DATA)
            for field, raw in RAW.items():
                self.assertEqual(rows["F001"][field], raw.strip() if legacy else raw)
                bad = dict(rows, F001={**rows["F001"], field: raw if legacy else raw.strip()})
                with self.assertRaises(ValueError):
                    v.validate({**files, s.DATA: json.dumps(bad)})
            two = v.read(files, v.card(2))
            two["功能"]["F001"]["输出"] += " "
            self.assertEqual(len(v.judge({**files, v.card(2): json.dumps(two)})[0]), 1)

    def test_legacy_needs_fresh_review(self):
        t = self.fixture(True)
        t.prepare_two()
        plan = {k: "test " + k for k in v.spec.DESIGN}
        plan.update(实现位置=s.CODE + "app.py", 规划说明="")
        t.put(3, 方案={"F001": plan}, 裁决="通过")
        files = s.snapshot(t.p)
        stamp = v.material(files, 3, v.judge(files)[0][-1]["摘要"])
        for prior in (stamp, "wrong"):
            self.assertEqual(len(v.judge({**files, v.review(3): json.dumps(dict(摘要=prior))})[0]), 2)
        t.act()
        t.check(3)
        self.assertEqual(v.read(t.old, v.review(3))["清单核对"], "四字段原文")

    def test_target(self):
        files = s.snapshot(self.fixture().p)
        target = v.target(files)
        self.assertEqual(target["清单原文"], 1)
        for wrong in (None, True, 1.0, "1", 2):
            with self.assertRaises(ValueError):
                v.target({v.TARGET: json.dumps(dict(target, 清单原文=wrong))})

    def test_compile(self):
        item = dict.fromkeys(v.spec.FIELDS, "合成")
        item.update(来源="合成")
        for field in RAW:
            for value in ("a\n", "b\r\n", "c\t", "前  ", " d", "　中文", "e\u0301\xa0"):
                inv = {"F001": {**item, field: value}}
                row = v.spec.compile_rows(inv)["清单"]["F001"]
                self.assertEqual(row[field], value)
            for invalid in (None, 1, "\r\n "):
                with self.assertRaises(ValueError):
                    v.spec.compile_rows({"F001": {**item, field: invalid}})
