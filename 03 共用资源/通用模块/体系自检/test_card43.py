import json
import re
import unittest

import test_verified as base
import project


class CardText(unittest.TestCase):
    def test_generated_card(self):
        original = {"用途": "计量  \r\n## 新段", "验法": '查 "值" ```\\尾\t'}

        class Example(base.RealRun):
            def put(self, n, **kw):
                if n == 2:
                    kw["功能"]["F001"].update(original)
                super().put(n, **kw)

        t = Example()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.finish()
        files = base.stage.snapshot(t.p)
        card = files["03 功能开发/功能卡.md"]
        self.assertNotIn("## 新段\n", card)
        self.assertTrue(all(line == line.rstrip() for line in card.splitlines()))
        for field, raw in original.items():
            line = next(line for line in card.splitlines() if line.startswith(f"- **{field}** "))
            fence, value = re.fullmatch(r".*?原文（JSON） (`+)(.*)\1", line).groups()
            self.assertNotIn(fence, value)
            self.assertEqual(json.loads(value), raw)
            self.assertEqual(base.v.read(files, base.stage.DATA)["F001"][field], raw)
        self.assertEqual(len(base.v.validate(files)), 7)

    def test_boundary(self):
        for field in ("用途", "验法"):
            for raw in (" x", "x ", "x\t", "　x　", "一\u2028二", "x\ny"):
                shown = project.card_text(field, raw)
                self.assertEqual(len(shown.splitlines()), 1)
                self.assertEqual(json.loads(shown.split("`")[1]), raw)
            self.assertEqual(project.card_text(field, "a `b`"), "a `b`")
        self.assertEqual(project.card_text("依赖", "路径 "), "路径 ")
