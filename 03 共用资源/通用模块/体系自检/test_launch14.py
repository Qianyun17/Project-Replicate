import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[3] / ".agents/skills/rae-app-build/scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("delivery", SCRIPTS / "delivery.py")
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)
import preflight


class LauncherTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX sh 启动器仅在 POSIX 实跑")
    def test_python_cli_args_stdin_streams_exit_and_restart(self):
        entry = "04 程序源码/tool.py"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / entry
            script.parent.mkdir()
            script.write_text(
                "import json,sys,os\n"
                "print(json.dumps({'args':sys.argv[1:], 'input':sys.stdin.read(), 'pid':os.getpid()}, ensure_ascii=False))\n"
                "print('错误流',file=sys.stderr)\n"
                "sys.exit(7 if 'fail' in sys.argv else 0)\n", encoding="utf-8")
            launcher = root / "启动.command"
            launcher.write_bytes(delivery.launchers("python", entry)["启动.command"])
            first = subprocess.run(["sh", str(launcher), "a b", "", "中文"], input="第一轮\n",
                                   text=True, capture_output=True)
            second = subprocess.run(["sh", str(launcher), "fail"], input="第二轮",
                                    text=True, capture_output=True)
            first_data = json.loads(first.stdout)
            second_data = json.loads(second.stdout)
            self.assertEqual((first_data["args"], first_data["input"]), (["a b", "", "中文"], "第一轮\n"))
            self.assertEqual((second_data["args"], second_data["input"]), (["fail"], "第二轮"))
            self.assertNotEqual(first_data["pid"], second_data["pid"])
            self.assertEqual((first.returncode, first.stderr), (0, "错误流\n"))
            self.assertEqual((second.returncode, second.stderr), (7, "错误流\n"))
            self.assertIn(b" %*", delivery.launchers("python", entry)["Start.cmd"])

    @unittest.skipUnless(os.name == "nt", "原生 Windows cmd 在当前系统不可用")
    def test_windows_cmd_native_args_stdin_streams_and_restart(self):
        self.assertIsNotNone(shutil.which("cmd"), "原生 Windows cmd 不可用")
        self.assertIsNotNone(preflight.windows_launcher_python(),
                             "PATH 无可用的 Windows Python 3.11+ 启动命令，请核实 py -3 或 python")
        entry = "04 程序源码/tool.py"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / entry
            script.parent.mkdir()
            script.write_text(
                "import json,sys,os\n"
                "print(json.dumps({'args':sys.argv[1:], 'input':sys.stdin.read(), 'pid':os.getpid()}, ensure_ascii=False))\n"
                "print('stderr',file=sys.stderr)\n"
                "sys.exit(7 if 'again' in sys.argv else 0)\n", encoding="utf-8")
            launcher = root / "Start.cmd"
            launcher.write_bytes(delivery.launchers("python", entry)["Start.cmd"])
            first = subprocess.run(["cmd", "/d", "/c", str(launcher), "a b", "", "中文"],
                                   input="中文 first\n", encoding="utf8", text=True, capture_output=True, timeout=15)
            second = subprocess.run(["cmd", "/d", "/c", str(launcher), "again"],
                                    input="second", encoding="utf8", text=True, capture_output=True, timeout=15)
            first_data = json.loads(first.stdout.strip())
            second_data = json.loads(second.stdout.strip())
            self.assertEqual((first_data["args"], first_data["input"]), (["a b", "", "中文"], "中文 first\n"))
            self.assertEqual((second_data["args"], second_data["input"]), (["again"], "second"))
            self.assertNotEqual(first_data["pid"], second_data["pid"])
            self.assertEqual((first.returncode, first.stderr.strip()), (0, "stderr"))
            self.assertEqual((second.returncode, second.stderr.strip()), (7, "stderr"))

    def test_html_launcher_keeps_browser_form(self):
        launcher = delivery.launchers("html", "04 程序源码/index.html")
        self.assertNotIn(b'"$@"', launcher["启动.command"])
        self.assertNotIn(b" %*", launcher["Start.cmd"])


if __name__ == "__main__":
    unittest.main()
