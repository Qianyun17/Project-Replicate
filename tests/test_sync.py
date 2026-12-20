import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/".agents/skills/rae-app-build/scripts"))
import sync
import project


def git(*args):
    return subprocess.check_output(["git", *args],text=True,stderr=subprocess.PIPE).strip()


class Stage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        git("init","--bare","--initial-branch=projects/development","remote")
        git("clone","remote","work")
        os.chdir("work")
        git("config","user.name","Local Test")
        git("config","user.email","test@example.invalid")
        git("config","commit.gpgsign","false")
        Path(".gitattributes").write_bytes((ROOT/".gitattributes").read_bytes())
        git("add",".gitattributes")
        git("commit","--allow-empty","-m","base")
        git("push","origin","HEAD")
        patcher=patch.object(sync,"ORIGINS",{git("remote","get-url","origin")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.name="P001 样例"
        self.p=project.folder(self.name)
        sync.sync("start",self.name,[])
        project.run("init",self.name)
        (self.p/project.DATA).write_bytes((ROOT/"02 应用复刻与开发/功能模板.json").read_bytes())
        self.files=[str(x) for x in self.p.rglob("*") if x.is_file()]

    def test_clone_and_conflict(self):
        with patch.object(sync, "transition", wraps=sync.transition) as check:
            sync.sync("建档",self.name,self.files)
        after = check.call_args.args[1]
        self.assertIn(project.STATUS, after)
        self.assertFalse(any("\\" in key for key in after))
        first=git("rev-parse","HEAD")
        sync.sync("功能",self.name,self.files)
        self.assertEqual(first,git("rev-parse","HEAD"))
        git("clone","../remote","../next")
        self.assertEqual((Path("../next")/self.p/project.STATUS).read_bytes(),(self.p/project.STATUS).read_bytes())
        git("-C","../next","-c","user.name=Test","-c","user.email=test@example.invalid","commit","--no-gpg-sign","--allow-empty","-m","other")
        git("-C","../next","push","origin","HEAD")
        with self.assertRaises(ValueError):
            sync.sync("功能",self.name,self.files)
        self.assertEqual(first,git("rev-parse","HEAD"))
        sync.sync("start",self.name,[])
        self.assertEqual(git("rev-parse","HEAD"),git("-C","../next","rev-parse","HEAD"))

    def test_exclusions(self):
        before=git("rev-parse","HEAD")
        for name in [self.p/".env",self.p/"sample.txt",Path("other.md")]:
            name.write_text("token=example123456789" if name.suffix==".txt" else "sample")
            with self.assertRaises(ValueError):
                sync.sync("修复",self.name,[str(name)])
        git("add","other.md")
        with self.assertRaises(ValueError):
            sync.sync("修复",self.name,self.files)
        self.assertEqual(git("diff","--cached","--name-only"),"other.md")
        self.assertEqual(git("rev-parse","HEAD"),before)

    def test_other_project(self):
        sync.sync("建档",self.name,self.files)
        first=git("rev-parse","HEAD")
        project.run("init","P002 独立任务")
        with self.assertRaises(ValueError):
            sync.sync("功能",self.name,self.files)
        self.assertEqual(first,git("rev-parse","HEAD"))

    def test_evidence(self):
        data=self.p/project.DATA
        data.write_text(data.read_text().replace('"未验证"','"通过"'))
        with self.assertRaises(ValueError):
            project.run("refresh",self.name)

    def test_iteration(self):
        import json
        path = self.p/project.DATA
        rows = json.loads(path.read_text())
        def save(n):
            rows["F001"]["人工次数"] = n
            rows["F002"]["人工次数"] = 0
            path.write_text(json.dumps(rows, ensure_ascii=False))
        def compare():
            return subprocess.check_output([sys.executable, "-B", str(Path(project.__file__).resolve()),
                                            "trend", self.name], text=True)
        save(0)
        sync.sync("建档", self.name, self.files)
        self.assertIn("暂无可比基线", compare())
        save(1)
        self.assertIn("F001 +1", compare())
        sync.sync("进度", self.name, self.files)
        self.assertIn("F001 +1", compare())
        self.assertTrue(git("ls-files","--",str(self.p/sync.TASKS)))
        self.assertTrue(git("ls-files","--",str(self.p/sync.IMPROVE)))

    def test_early_source_rejected(self):
        path=self.p/'04 程序源码/app.py'
        path.write_text('print(1)')
        for action in ('建档','暂停','修复','功能','交付'):
            with self.assertRaises(ValueError):
                sync.sync(action,self.name,self.files+[str(path)])
        self.assertFalse(git('diff','--cached','--name-only'))
