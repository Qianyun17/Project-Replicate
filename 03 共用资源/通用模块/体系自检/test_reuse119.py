"""Read-only, current-installation evidence and stage-specific suggestions."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / '.agents/skills/rae-app-build/scripts'))
import continuity
import resources
import reuse
import verified as v


def snapshot(request='记录排序'):
    return {
        v.TARGET: json.dumps(dict(名称='Demo', 链接='local:demo', 请求=request, 版本=6)),
        v.card(1): json.dumps(dict(任务='排序')),
        v.card(2): json.dumps(dict(功能={
            'F001': dict(名称='查询', 方式='配置', 模板='M002', 模板版本='old', 人工='历史说明'),
            'F002': dict(名称='查看', 方式='配置', 模板='按键数量账', 模板版本='1.0.2', 人工次数=0),
            'F003': dict(名称='刷新', 方式='自研', 人工次数=False),
        })),
    }


class Reuse(unittest.TestCase):
    def test_stage_and_task(self):
        files = snapshot()
        self.assertEqual(set(reuse.advice(ROOT, files, 0)['资产候选']), {'T001'})
        compare = reuse.advice(ROOT, snapshot('逐字核对文本交接'), 0)['资产候选']
        self.assertEqual(set(compare), {'T001', 'M004'})
        self.assertNotIn('声明', compare['M004'])
        for task in ('库存登记', '按订单排序', 'sku changes'):
            module = reuse.advice(ROOT, snapshot(task), 0)['资产候选']['M002']
            self.assertIn('专用新库', module['例外'])
            self.assertEqual(len(module['源码摘要']), 64)
        reports = [reuse.advice(ROOT, files, n) for n in range(8)]
        self.assertEqual(len({r['本步'] for r in reports}), 8)
        self.assertNotIn('M002', reports[1]['资产候选'])
        self.assertIn('M001', reports[4]['资产候选'])
        self.assertIn('反例', reports[5]['本步'])
        self.assertIn('candidate-confirmation', reports[7]['本步'])
        self.assertEqual(files, snapshot())

    def test_review_does_not_infer_use_or_pending_work(self):
        report = reuse.advice(ROOT, snapshot(), 7)
        self.assertEqual(report['资产候选']['M002']['声明'], {'F001':'版本待核','F002':'同版声明'})
        self.assertEqual(report['复盘核对']['二卡人工次数未核'], ['F001','F003'])
        self.assertNotIn('历史说明', str(report))
        self.assertNotIn('计入', str(report))
        self.assertNotIn('待办', str(report))

    def test_changed_evidence_stays_local(self):
        original = continuity.read_item
        identify = resources.fingerprint
        def read(root, name):
            return b'changed' if name.endswith('test_coordination.py') else original(root, name)
        def digest(path):
            return 'changed' if path.name == 'ledger.py' else identify(path)
        with patch.object(continuity, 'read_item', read), patch.object(resources, 'fingerprint', digest):
            report = reuse.advice(ROOT, snapshot(), 5)
            self.assertEqual(report['记录']['I001'], {'状态':'待核'})
            self.assertEqual(report['记录']['I002']['状态'], '已复验')
            self.assertEqual(report['资产候选']['M002'], {'状态':'待核'})
            self.assertIn('例外', report['资产候选']['M001'])
            with self.assertRaises(ValueError):
                resources.resources([])
        self.assertIn('资产待核', reuse.advice(ROOT, {}, 3))
