import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_verified
import intake
import workflow
import stage
import start


class StopDisplay(unittest.TestCase):
    def test_pause_registry_reference(self):
        reference = '- **管理暂停**　`00 工作台/暂停项目.json` 未命中 OpenRefine；项目内无 `暂停.md`。'
        cases = (
            (reference, []),
            ('请核对 暂停项目.json。', []),
            (reference + ' 用户要求暂停本项目。', ['停撤提示']),
            (reference + ' 用户撤回此任务，停止执行。', ['停撤提示']),
            (reference + '\n> 疑似引用「暂停项目。」', ['疑似或引用']),
            ('此前暂停本次复刻，现已重新授权。详见 暂停项目.json。', ['历史停撤', '另述新授权待核']),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(intake.withdrawal({intake.NOTE: text}), expected)

    def test_current_workflow(self):
        run = test_verified.RealRun()
        self.addCleanup(run.doCleanups)
        run.setUp()
        board = Path(stage.BOARD_HOLDS)
        board.parent.mkdir(exist_ok=True)
        board.write_text('{}')
        note = run.p / intake.NOTE
        def call(action, data=None):
            with patch.object(start, 'doctor', return_value={'提交':'a'*40, '方法摘要':'b'*64}):
                return workflow.execute(SimpleNamespace(action=action, project='Units', input=data, client='local'))
        for full in (False, True):
            if full:
                run.finish()
            note.write_text('用户撤回了上次的测试报告，项目仍在正常开发。', encoding='utf8')
            self.assertIn('执行入口', call('first'))
            for local in ('暂停项目中的局部工作。','暂停项目测试。','暂停开发环境更新。','暂停上传报告。','用户未暂停本次复刻。','无需暂停该项目。'):
                self.assertFalse(intake.withdrawal({intake.NOTE:local}))
            for text in ('用户暂停本次复刻。','请暂停该项目的开发。','暂停任务，等本人确认。','本轮暂停推进。','此前暂停本次复刻，现已重新授权。','用户已取消本次复刻，请勿继续。', '历史上用户撤回此任务。用户重新授权。'):
                note.write_text(text, encoding='utf8')
                self.assertEqual(intake.locate("https://example.invalid/units")["状态"], "交接停撤待核")
                with patch('cycle.save',side_effect=AssertionError):
                    for action in ('first','tasks','cycle','handoff','bundle'):
                        result = call(action)
                        self.assertIn('停撤待核', result)
                        self.assertNotIn('执行入口', result)
                        self.assertNotIn('交接包', result)
                        self.assertNotIn('rae.py next', json.dumps(result,ensure_ascii=False))
                    if full:
                        data = Path('before.json')
                        data.write_text('{}')
                        self.assertTrue(call('bundle',data)['差异'])
                        with self.assertRaises(ValueError):
                            call('handoff', data)
                board.write_text(json.dumps({'Units':'暂停'}))
                with self.assertRaisesRegex(ValueError,'暂停'):
                    call('bundle')
                board.write_text('{}')
            note.unlink()
