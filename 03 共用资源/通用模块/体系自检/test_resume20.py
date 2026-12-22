import unittest
from pathlib import Path
import test_verified as base
import rae


class Resume(unittest.TestCase):
    setUp = base.RealRun.setUp
    act = base.RealRun.act

    def test_local_board(self):
        self.assertEqual(rae.resume_project(None), self.p)
        board = Path(rae.project.BOARD)
        body = board.read_text(encoding='utf8')
        board.write_text('', encoding='utf8')
        with self.assertRaisesRegex(ValueError, '未完成登记'):
            rae.resume_project(None)
        board.write_text(body + '损坏', encoding='utf8')
        with self.assertRaises(ValueError):
            rae.resume_project(None)
        self.assertEqual(rae.resume_project('Units'), self.p)

    def test_ambiguous(self):
        rae.start(rae.project.folder('Trial Two'), 'https://example.invalid/two', None)
        with self.assertRaisesRegex(ValueError, '未完成登记'):
            rae.resume_project(None)
        progress = rae.project.folder("Trial Two") / rae.project.STATUS
        progress.write_text("render 中断", encoding="utf8")
        with self.assertRaisesRegex(ValueError, '未完成登记'):
            rae.resume_project(None)
        self.assertEqual(rae.resume_project("Units"), self.p)
        rae.advance(rae.project.folder('Trial Two'), 'next')
        with self.assertRaisesRegex(ValueError, '多个任务'):
            rae.resume_project(None)
        self.assertEqual(rae.resume_project('Trial Two').name, 'Trial Two')
        for bad in ['../Units', 'Missing', '']:
            with self.assertRaises(ValueError):
                rae.resume_project(bad)
