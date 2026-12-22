"""Exercise the documented commands in a disposable issue store."""
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class IssueTiming(unittest.TestCase):
    def test_loaded_sequence(self):
        loader = ROOT / ".agents/skills/rae-app-teardown/scripts/load.py"
        build = subprocess.check_output([sys.executable, "-B", "-X", "utf8", str(loader), "build"],
                                        cwd=ROOT).decode("utf-8")
        for guide in (build, (ROOT / "AGENTS.md").read_text(encoding="utf-8")):
            self.assertIn("再改产品", guide)
            self.assertIn("文件路径", guide)
            self.assertIn("缩例取证", guide)

    def test_examples(self):
        guide = (ROOT / "02 应用复刻与开发/问题记录与续作.md").read_text(encoding="utf-8")
        example = guide.split("### 临时对照", 1)[-1].split("\n###", 1)[0]
        commands = [shlex.split(line) for line in example.splitlines() if line.startswith("python3 ")]
        self.assertEqual([args[3] for args in commands], ["list", "add", "update", "history"])
        for args in commands:
            self.assertEqual(args[:3], ["python3", "-B", "00 工作台/系统配置/issue_workflow.py"])
        listing, add, update, history = commands
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "00 工作台/系统配置/").mkdir(parents=True)
            shutil.copyfile(ROOT / "00 工作台/系统配置/issue_workflow.py", root / "00 工作台/系统配置/issue_workflow.py")

            def run(args, reject=False):
                result = subprocess.run([sys.executable, "-X", "utf8", *args[1:]],
                                        cwd=root, capture_output=True)
                if reject:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertTrue(result.stderr)
                    return
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            run(["python3", "-B", "00 工作台/系统配置/issue_workflow.py", "setup"])
            self.assertEqual(run(listing), [])
            for command in (add, update):
                path = root / command[command.index("--evidence") + 1]
                self.assertTrue(path.is_relative_to(root / ".local"))
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as f:
                    f.write(command[3].encode())
            run(add[:-1] + ["反例正文"], reject=True)
            self.assertEqual(run(listing), [])
            run(add)
            row, = run(listing)
            history[4] = update[4] = row["id"]
            first, = run(history)
            self.assertEqual(first["revision"], 1)
            run(update[:-1] + ["反例正文"], reject=True)
            self.assertEqual(run(history), [first])
            second = run(update)
            self.assertEqual(second["revision"], 2)
            run(update, reject=True)
            self.assertEqual(run(history), [first, second])
            for record in (first, second):
                path, = record["evidence"]
                self.assertEqual(record["evidence"][path], hashlib.sha256((root / path).read_bytes()).hexdigest())
