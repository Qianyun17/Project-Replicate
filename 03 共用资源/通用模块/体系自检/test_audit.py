import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT/'.agents/skills/rae-app-build/scripts'
sys.path.insert(0, str(SCRIPT))
import audit
import stage


class Audit(unittest.TestCase):
    def setUp(self):
        self.raw = (ROOT/'02 应用复刻与开发/功能模板.json').read_text()
        self.rows = stage.parse(self.raw)

    def test_impact(self):
        old = stage.parse(self.raw)
        self.rows['F001']['模板版本'] = '2'
        self.assertEqual(audit.changes(old, self.rows),
                         ({'F001': ['模板版本']}, ['F001', 'F002']))
        del self.rows['F002']
        self.assertEqual(audit.changes(old, self.rows)[0]['F002'], ['移除'])

    def test_records(self):
        files = {stage.TEST: '合成记录'}
        stamps, missing = audit.review_cases(files, self.rows)
        self.assertEqual(len(missing), 6)
        cases = {k: {kind: dict(输入=kind, 预期='3', 实得='3', 摘要=v, 证据=stage.TEST, 证据摘要=stage.digest(files[stage.TEST]))
                     for kind in audit.KINDS} for k, v in stamps.items()}
        files[audit.CASES] = json.dumps(cases)
        self.assertFalse(audit.review_cases(files, self.rows)[1])
        files[stage.TEST] = '替换记录'
        self.assertEqual(len(audit.review_cases(files, self.rows)[1]), 6)
        files[stage.TEST] = '合成记录'
        self.rows['F001']['操作'] = '改动上游'
        self.assertEqual(len(audit.review_cases(files, self.rows)[1]), 6)
        self.rows = stage.parse(self.raw)
        files[stage.CODE+'app.py'] = 'raise RuntimeError'
        self.assertEqual(len(audit.review_cases(files, self.rows)[1]), 6)
        del files[stage.CODE+'app.py']
        cases['F001']['正常']['实得'] = '4'
        cases['F002']['新样本']['证据'] = '../其他.md'
        files[audit.CASES] = json.dumps(cases)
        self.assertEqual(len(audit.review_cases(files, self.rows)[1]), 2)

    def test_lookup(self):
        self.assertEqual(list(audit.lessons(audit.catalog(ROOT), ['功能拆分']))[0], 'I001')

    def test_fresh_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(rel, data):
                path = root/rel
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(data, encoding='utf8')
            def run(*args):
                return subprocess.check_output(args, cwd=root, text=True).strip()
            cmd = [sys.executable, '-B', SCRIPT/'audit.py', 'P999 测试']
            write(stage.BOARD_HOLDS, '{"P999":"暂停"}')
            self.assertIn('暂停', run(*cmd))
            write(stage.BOARD_HOLDS, '{}')
            write('03 共用资源/持续改进.json', '{}')
            register = stage.folder(cmd[-1])/stage.DATA
            write(register, self.raw)
            run('git', 'init', '-q')
            run('git', 'add', '.')
            run('git', '-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')
            write(register, self.raw.replace('读取订单', '读取明细'))
            before = run('git', 'diff')
            report = json.loads(run(*cmd, '--base', run('git', 'rev-parse', 'HEAD')))
            self.assertEqual(report['建议复测顺序'], ['F001', 'F002'])
            self.assertEqual(before, run('git', 'diff'))
            write(stage.folder(cmd[-1])/stage.HOLD, '暂停')
            self.assertIn('暂停', run(*cmd))
