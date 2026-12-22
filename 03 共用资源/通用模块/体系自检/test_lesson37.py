"""Current evidence is advice, never a project decision."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / '.agents/skills/rae-app-build/scripts'))
import continuity


class Lessons(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / continuity.CATALOG
        self.path.parent.mkdir()
        self.entries = {}
        (self.root / 'tests').mkdir()
        for key, data in (('I001', b'first'), ('I002', b'second')):
            name = f'tests/{key}.txt'
            (self.root / name).write_bytes(data)
            self.entries[key] = dict(
                来源='合成样例', 适用='结果比对', 例外='输入不一致', 方法='逐项核实',
                版本='1', 证据=name, 复验='对照原件', 撤回='保留历史', 状态='已复验',
                sha256=hashlib.sha256(data).hexdigest())

    def read(self):
        self.path.write_text(json.dumps(self.entries), encoding='utf8')
        return continuity.advice(self.root)['记录']

    def test_mixed(self):
        first = self.entries['I001']
        for i, state in enumerate(('候选', '已撤回', '非法'), 3):
            self.entries[f'I00{i}'] = dict(first, 状态=state, 方法='不应显示')
        result = self.read()
        for k in ('来源', '适用', '例外', '方法', '证据', '版本', 'sha256'):
            self.assertEqual(result['I001'][k], first[k])
        for i, state in enumerate(('候选', '已撤回', '待核'), 3):
            self.assertEqual(result[f'I00{i}'], {'状态': state})

    def test_only_affected_item(self):
        path = self.root / self.entries['I001']['证据']
        old = path.read_bytes()
        path.write_bytes(old + b' ')
        for _ in range(2):
            result = self.read()
            self.assertEqual(result['I001'], {'状态': '待核'})
            self.assertEqual(result['I002']['状态'], '已复验')
            with self.assertRaises((ValueError, OSError)):
                continuity.catalog(self.root)
            path.unlink(missing_ok=True)
        path.write_bytes(old)
        self.assertEqual(self.read()['I001']['状态'], '已复验')
        self.entries['I001']['证据'] = 'tests/../' + self.entries['I001']['证据']
        self.assertEqual(self.read()['I001'], {'状态': '待核'})

    def test_bad_catalog(self):
        for raw in ('{', '{"I001":{},"I001":{}}', '[]'):
            self.path.write_text(raw, encoding='utf8')
            self.assertEqual(continuity.advice(self.root)['状态'], '待核')
