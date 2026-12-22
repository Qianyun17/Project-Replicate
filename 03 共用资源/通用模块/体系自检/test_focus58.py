"""Only web advice changes. The host still verifies raw interactions."""
import unittest

import test_verified as base
from test_verified import rae, stage
import blind


class FocusHints(unittest.TestCase):
    def test_web_and_default_packet(self):
        rows = [dict(id="A", binding="b", case="新样本", input="  x  ")]
        default = blind.packet(rows, [])
        self.assertEqual(default, blind.packet(rows, [], web=False))
        packet = blind.packet(rows, [], web=True)
        self.assertEqual(packet["rows"], rows)
        self.assertEqual(packet["rows"][0]["input"], "  x  ")
        for role in ("operator", "reviewer"):
            self.assertTrue(packet[role].startswith(default[role]))
            self.assertNotIn("焦点", default[role])
            self.assertNotIn("  x  ", packet[role])
            for word in ("焦点", "空格", "误删", "提交前", "退回"):
                self.assertIn(word, packet[role])

    def test_web_guide(self):
        for web in (True, False):
            with self.subTest(web=web):
                run = base.RealRun()
                run.setUp()
                try:
                    run.prepare(web=web)
                    before = stage.snapshot(run.p)
                    hint = run.act("status")[0]["触发核对"]
                    self.assertEqual("焦点" in hint, web)
                    self.assertEqual(before, stage.snapshot(run.p))
                    (run.p / rae.intake.NOTE).write_text("用户暂停本次复刻。", encoding="utf8")
                    self.assertNotIn("触发核对", run.act("status")[0])
                finally:
                    run.doCleanups()
