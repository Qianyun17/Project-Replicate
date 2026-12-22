import os
import tempfile
import unittest
from pathlib import Path

import rae
import update_check as u


class UpdateCheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        for name in ("可复用资产.json", "持续改进.json", "方法索引.md"):
            p = Path("03 共用资源", name)
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(b"{}")
        holds = Path(rae.s.BOARD_HOLDS)
        holds.parent.mkdir()
        holds.write_text("{}", encoding="utf8")

    def test_empty_and_drift(self):
        guide = Path("03 共用资源/通用模块/README.md")
        guide.parent.mkdir()
        guide.write_bytes(b"guide")
        old = u.inventory()
        self.assertEqual(old["通用模块"], {})
        Path(rae.project.BASE).mkdir()
        self.assertEqual(u.metadata({})[1]["复盘"], {})
        path = Path(".local/个人经验/a.md")
        path.parent.mkdir(parents=True)
        path.write_bytes(b"one")
        new = u.inventory()
        self.assertEqual(u.changed(old, new), ["个人经验"])
        path.write_bytes(b"two")
        self.assertEqual(u.changed(new, u.inventory()), ["个人经验"])
        path.unlink()
        self.assertEqual(u.inventory(), old)

    def test_history_is_append_only(self):
        old = u.inventory()
        p = Path(".local/rae-history/1.json")
        p.parent.mkdir(parents=True)
        p.write_bytes(b"one")
        new = u.inventory()
        self.assertFalse(u.changed(old, new))
        p.write_bytes(b"two")
        self.assertEqual(u.changed(new, u.inventory()), ["历史回执"])

    def test_uncertain_and_busy(self):
        with rae.single_writer():
            with self.assertRaisesRegex(ValueError, "写锁"):
                u.check(rae, "before", None)
        Path(rae.s.BOARD_HOLDS).write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "暂停清单"):
            u.check(rae, "before", None)

    def test_skip_secret(self):
        p = Path(".local/个人经验/.env")
        p.parent.mkdir(parents=True)
        p.write_bytes(b"fixture")
        self.assertEqual(u.inventory()["个人经验"], {})

    def test_local_pause_without_board(self):
        folder = Path(rae.project.BASE, "合成")
        flag = folder / rae.s.HOLD
        flag.parent.mkdir(parents=True)
        flag.touch()
        self.assertEqual(u.metadata({})[0], 1)
        flag.unlink()
        note = flag.with_name("接手核对.md")
        note.write_text("当前状态：暂停中。", encoding="utf8")
        self.assertEqual(u.metadata({})[0], 1)
        self.assertEqual(u.metadata({"合成": "暂停"})[0], 1)
        note.write_bytes(b"\xff")
        with self.assertRaisesRegex(ValueError, "接手核对"):
            u.metadata({})
        self.assertEqual(note.read_bytes(), b"\xff")
