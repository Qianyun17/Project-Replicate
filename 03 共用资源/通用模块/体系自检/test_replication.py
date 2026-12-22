import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import test_stages as fixture
import replicate
import stage


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,Path.cwd())
        os.chdir(tmp.name)
        self.name='P888 合成流程检查'
        self.p=stage.folder(self.name)
        self.board=Path(stage.BOARD_HOLDS)
        self.board.parent.mkdir()
        self.board.write_text('{"P777":"暂停"}',encoding='utf8')

    def test_new(self):
        root=fixture.ROOT
        Path('00 工作台/系统配置/').mkdir(parents=True)
        shutil.copy(root/'00 工作台/系统配置/start.py','00 工作台/系统配置/')
        shutil.copytree(root/'.agents/skills/rae-app-build/scripts','.agents/skills/rae-app-build/scripts')
        Path('03 共用资源').mkdir()
        Path('03 共用资源/持续改进.json').write_text('{}')
        for rel in ['AGENTS.md','.agents/skills/rae-app-teardown/scripts/load.py','启动.command','Start.ps1']:
            Path(rel).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy(root/rel,rel)
        cmd=[sys.executable,'-B','00 工作台/系统配置/start.py',self.name]
        def execute(*args):
            return json.loads(subprocess.check_output(cmd+list(args)))
        self.assertIn('用户目标',execute('--new','合成需求')['下一步'])
        self.assertIn('用户目标',execute()['下一步'])
        self.assertFalse((self.p/stage.STATE).exists())
        self.assertFalse(stage.sources(stage.snapshot(self.p)))
        with self.assertRaises(ValueError):
            replicate.create(self.name,'不同目标')
        with self.assertRaises(ValueError):
            replicate.create('P777 测试','暂停项目')
        with self.assertRaises(ValueError):
            replicate.regression(self.name)

    def test_regression(self):
        fixture_case=fixture.Flow()
        fixture_case.setUp()
        files=fixture.complete(fixture_case.f,3)
        files[stage.PROBE]=fixture.document(['输入与命令','阈值与实测','依赖与成本','结论与后备'])
        files=fixture.complete(files,4)
        for k,v in files.items():
            f=self.p/k
            f.parent.mkdir(exist_ok=True,parents=True)
            f.write_bytes(v.encode('utf8'))
        with self.assertRaisesRegex(ValueError,'无 test'):
            replicate.regression(self.name)
        test=self.p/'05 测试与验收/test_fixture.py'
        test.parent.mkdir()
        target=self.p/stage.CODE/'sample.py'
        target.parent.mkdir()
        test.write_text('import unittest, sample\nclass Check(unittest.TestCase):\n    def test_value(self): self.assertEqual(sample.value,2)\n')
        with contextlib.redirect_stderr(io.StringIO()):
            target.write_text('value=1')
            self.assertIn('未通过',replicate.regression(self.name)['结果'])
            target.write_text('value=2')
            self.assertIn('不可沿用',replicate.latest(self.name,stage.snapshot(self.p)))
            self.assertEqual(replicate.regression(self.name)['结果'],'测试通过')
            self.assertEqual(len(replicate.receipt(self.name).read_text().splitlines()),2)
            test.write_text('import unittest')
            self.assertNotEqual(replicate.regression(self.name)['结果'],'测试通过')
        (self.p/stage.PLAN).write_text('changed')
        self.assertEqual(replicate.guidance(stage.snapshot(self.p))[0],2)
        with self.assertRaises(ValueError):
            replicate.regression(self.name)
