import unittest
from unittest.mock import patch
import json
from pathlib import Path
import test_verified as base
import rae
import issue_workflow as issues


class Handoff(unittest.TestCase):
    setUp = base.RealRun.setUp
    act = base.RealRun.act

    def prepare(self):
        method = patch.object(rae, 'release', return_value='fixture')
        method.start()
        self.addCleanup(method.stop)
        Path('.local').mkdir(exist_ok=True)
        rae.INSTALL.write_text(json.dumps({'方法':'fixture'}))
        holds = Path(rae.s.BOARD_HOLDS)
        holds.write_text('{}')
        issues.connect(Path.cwd()).close()
        return rae.handoff_snapshot(self.p)[0]['本单交接']['现场摘要']

    def test_binding(self):
        stamp = self.prepare()
        self.assertEqual(len(stamp),64)
        out, _ = rae.handoff_snapshot(self.p,stamp)
        self.assertEqual(out['本单交接']['比对'],'现场对应')
        self.assertNotEqual(out['独核记录状态'],'本轮已读取')
        self.assertRaises(ValueError,rae.handoff_snapshot,self.p,'')
        issues.record(Path.cwd(), 'Units', '记录变更', '仅检查同项目修订后不可沿用旧摘要', [])
        self.assertRaises(ValueError,rae.handoff_snapshot,self.p,stamp)

    def test_drift(self):
        stamp = self.prepare()
        (self.p / 'README.md').write_text('changed')
        self.assertRaises(ValueError,rae.handoff_snapshot,self.p,stamp)
        with patch('receipt.installation_id',side_effect=['a','b']):
            self.assertRaises(ValueError,rae.handoff_snapshot,self.p)
        (self.p / rae.intake.NOTE).write_text('用户暂停本次复刻。',encoding='utf8')
        self.assertIsNone(rae.handoff_snapshot(self.p)[0]['本单交接']['现场摘要'])
