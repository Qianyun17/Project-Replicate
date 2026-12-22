import json
import tempfile
import os
from pathlib import Path
import unittest
import rae
import issue_workflow as issues
from intake import locate
import stage


class NewUser(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.root = Path.cwd()
        path = Path(stage.BOARD_HOLDS)
        path.parent.mkdir()
        path.write_bytes(rae.dump({'P001':'暂停'}))
        issues.setup(self.root)
        self.p = stage.folder("项目 A")
        rae.start(self.p, 'https://example.invalid', None)

    def test_lookup_and_local_issue(self):
        self.assertEqual(locate('https://EXAMPLE.invalid:443/')['项目'], self.p.name)
        self.assertEqual(locate('https://example.invalid/x','P001 A')['状态'], '暂停')
        self.assertIn('冲突', locate('https://example.invalid/x',self.p.name)['状态'])
        self.assertIn('未命中', locate('https://example.invalid/b','B')['状态'])
        row = issues.record(self.root,self.p.name,'调试','缺证，待核', [str(self.p / rae.v.TARGET)])
        report,_ = rae.advance(self.p,'status')
        self.assertEqual(report['本机问题'][0]['id'],row['id'])
        self.assertEqual(report['请求性质'],'缺参生成')
        if os.name == "nt":
            self.assertTrue(report['复核命令'].endswith(' next "项目 A"'))
        self.assertEqual(report['公开经验']['state'],'empty')
        (self.p / stage.HOLD).write_text('暂停', encoding='utf8')
        self.assertEqual(locate('https://example.invalid')['状态'], '暂停')

    def test_current_handoff_keeps_checked_interpreter(self):
        from argparse import Namespace
        from unittest.mock import patch
        import workflow
        rae.advance(self.p, "begin")
        with patch("preflight.command_prefix", return_value="python3.12 "):
            for mode in ("first", "tasks", "cycle", "handoff", "bundle"):
                with self.subTest(mode=mode):
                    report = workflow.execute(Namespace(action=mode, project=self.p.name))
                    self.assertEqual(report["执行入口"], 'python3.12 -B -X utf8 \"00 工作台/系统配置/rae.py\" next "项目 A"')
                    self.assertEqual(report["有效阶段"], 0)

    def test_read_lock(self):
        with self.assertRaises(ValueError):
            with rae.single_writer(readonly=True):
                pass
        with rae.single_writer():
            with self.assertRaises(ValueError):
                with rae.single_writer(readonly=True):
                    pass
        with rae.single_writer(readonly=True):
            with rae.single_writer(readonly=True):
                pass

    def test_missing_git_at_start(self):
        from unittest.mock import patch
        with patch.object(rae.preflight, "git_available", return_value=False):
            self.assertIn("Git可启动", rae.preflight.inspect(self.root)["需用户补齐"])

    def test_windows_missing_stack_and_legacy(self):
        from unittest.mock import patch
        with patch.object(rae.preflight.platform,"system",return_value="Windows"), \
             patch.object(rae.preflight,"chrome_available",return_value=False), \
             patch.object(rae.preflight,"installed",return_value=False):
            r=rae.preflight.inspect(self.root, "teardown", ["visual"])
            self.assertEqual(set(r["需用户补齐"]), {"Google Chrome","Python Playwright","Pillow"})
            self.assertEqual(set(r["补齐建议"]),set(r["需用户补齐"]))
            self.assertIn('00 工作台/系统配置/rae.py" doctor teardown --need visual', r["操作指引"][0])
            self.assertNotIn("py -3", r["操作指引"][0])
        old=self.root / "05 问题与改进/复刻问题/项目 A.md"
        old.parent.mkdir(parents=True,exist_ok=True)
        old.write_bytes(b"history")
        self.assertEqual(issues.public_list(self.root,self.p.name)["state"], "unknown_missing_index")

    def test_device_name(self):
        original = set(self.p.parent.iterdir())
        for name in ("CON", "aux", "NuL", "prn", "Com1", "LPT9"):
            p = rae.project.folder(name)
            for action in (lambda: locate("https://other.invalid", name),
                           lambda: rae.start(p, "https://other.invalid", None),
                           lambda: rae.project.run("init", name)):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Windows"):
                    action()
            self.assertEqual(set(self.p.parent.iterdir()), original)
        for name in ("Console", "COM10", "AUX 项目", "P002 CON"):
            self.assertIn("未命中", locate("https://other.invalid", name)["状态"])
        self.assertEqual(locate("https://example.invalid","aux")["项目"], self.p.name)
