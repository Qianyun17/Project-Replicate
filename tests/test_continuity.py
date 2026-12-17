import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
S = Path('.agents/skills/rae-app-build/scripts')
sys.path.insert(0, str(ROOT/S))
import continuity as c


class Continuity(unittest.TestCase):
    def test_exclusions(self):
        entry = dict(来源='A',适用='导入',例外='空表',方法='检查列',版本='1',
                     证据='tests/a.py',复验='合成样本',撤回='回到默认',状态='已复验',
                     sha256=hashlib.sha256(b'ok').hexdigest())
        def load(**changes):
            return c.validate(json.dumps({'I900':{**entry,**changes}}), lambda _: b'ok')
        self.assertIn('I900',load())
        for state in ('候选','已撤回'):
            self.assertEqual(load(状态=state),{})
        for changes in ({'sha256':'stale'},{'证据':'tests/../outside'},{'适用':''},{'状态':'待评估'}):
            with self.assertRaises(ValueError):
                load(**changes)

    def test_second_clone(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp)/'first', Path(tmp)/'second'
            def cmd(root,*args):
                return subprocess.check_output(args, cwd=root, text=True)
            def run(root,script,*args):
                return cmd(root,sys.executable,'-B',str(S/script),*args)
            for d in ('.agents','02 应用复刻与开发'):
                shutil.copytree(ROOT/d,first/d,ignore=shutil.ignore_patterns('__pycache__'))
            cmd(first,'git','init','-q')
            test = first/'tests/check.txt'
            test.parent.mkdir()
            test.write_bytes(b'fixture')
            db = first/c.CATALOG
            db.parent.mkdir()
            entry = dict(来源='P901',适用='合成测试',例外='真实业务',方法='核对列名',版本='1',
                         证据='tests/check.txt',复验='比对样本',撤回='恢复默认',状态='候选',
                         sha256=hashlib.sha256(test.read_bytes()).hexdigest())
            db.write_text(json.dumps({'I901':entry}))
            run(first,'project.py','init','P901 A')
            self.assertNotIn('I901',run(first,'continuity.py'))
            entry['状态']='已复验'
            db.write_text(json.dumps({'I901':entry}))
            cmd(first,'git','add','.')
            cmd(first,'git','-c','user.name=Test','-c','user.email=test@example.invalid',
                'commit','--no-gpg-sign','-qm','synthetic')
            cmd(first,'git','clone','-q','--no-local','.',str(second))
            run(second,'project.py','init','P902 B')
            loader = second/'.agents/skills/rae-app-teardown/scripts/load.py'
            self.assertIn('I901',cmd(second,sys.executable,'-B',str(loader),'build'))
            self.assertIn('I901',run(second,'continuity.py','P902 B','--prepare'))
            report = second/'04 复刻项目总站/P902 B'/c.REPORT
            report.write_text('保留已有记录',encoding='utf8')
            self.assertIn('保留已有记录',run(second,'continuity.py','P902 B','--prepare'))
            (second/'tests/check.txt').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                c.catalog(second)
