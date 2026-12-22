"""All self-invocations below are data only. No real interpreter discovery in tests."""
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_verified as base
from test_verified import stage, v
import probe_guard as guard

PREFIX = "import sys, subprocess\n"
SYSTEM = """if sys.executable!='/usr/bin/python3':
    sys.exit(subprocess.call(['/usr/bin/python3','-I',__file__]))
"""
OTHER = b"/Applications/Xcode.app/Contents/Developer/usr/bin/python3\n"


class Guard(unittest.TestCase):
    def test_identity(self):
        with patch.object(sys, "platform", "darwin"), patch.object(sys, "executable", "/a"), \
                patch.object(subprocess, "run") as read:
            for output, error, code, reason in [
                (OTHER, b"", 0, "反复启动"),
                (b"/usr/bin/python3\n", b"", 0, ""),
                (b"relative", b"", 0, "待核"),
                (b"/a\n/b\n", b"", 0, "待核"),
                (OTHER, b"warning", 0, "待核"),
                (OTHER, b"", 1, "待核"),
            ]:
                read.reset_mock()
                read.return_value = subprocess.CompletedProcess([], code, output, error)
                if reason:
                    with self.assertRaisesRegex(ValueError, reason):
                        guard.check_probe(PREFIX + SYSTEM)
                else:
                    guard.check_probe(PREFIX + SYSTEM)
                read.assert_called_once_with(
                    ["/usr/bin/python3", "-I", "-c", "import sys;print(sys.executable)"],
                    cwd="/", stdin=subprocess.DEVNULL, capture_output=True, timeout=4)
            for error in [PermissionError(), subprocess.TimeoutExpired([], 4)]:
                read.reset_mock()
                read.side_effect = error
                with self.assertRaisesRegex(ValueError, "待核"):
                    guard.check_probe(PREFIX + SYSTEM)
                read.assert_called_once()

    def test_direction(self):
        call = "subprocess.run([sys.executable, __file__])"
        with patch.object(sys, "platform", "darwin"), patch.object(sys, "executable", "/a"), \
                patch.object(subprocess, "run") as read:
            for test in ["'/a' == sys.executable", "sys.executable != '/b'",
                         "sys.executable == '/b': pass\nelse"]:
                with self.assertRaisesRegex(ValueError, "未启动"):
                    guard.check_probe(PREFIX + f"if {test}: {call}")
            isolated = SYSTEM.replace("['/usr/bin/python3'", "[sys.executable")
            with self.assertRaisesRegex(ValueError, "待核"):
                guard.check_probe(PREFIX + isolated)
            for code in [
                isolated.replace("__file__", "__file__, 'child'"),
                SYSTEM.replace("__file__", "__file__, 'child'"),
                SYSTEM.replace("__file__", "'other.py'"),
                SYSTEM.replace("/usr/bin/python3", "/another"),
                SYSTEM.replace("!=", "=="),
                "sys.exit()\n" + SYSTEM,
                "def main():\n    " + SYSTEM.replace("\n", "\n    "),
                "if sys.executable == '/a': sys.exit(); " + call,
                "if sys.executable == '/a' and len(sys.argv)==1: " + call,
                "if sys.executable == '/a': subprocess.run([sys.executable, __file__], env={})",
            ]:
                guard.check_probe(PREFIX + code)
            read.assert_not_called()

    def test_before_launch_and_retry(self):
        t = base.RealRun()
        t.setUp()
        self.addCleanup(t.doCleanups)
        features = t.prepare_two()
        row = {k: "test " + k for k in v.spec.DESIGN}
        row.update(实现位置=stage.CODE+"app.py", 规划说明="")
        t.put(3, 方案={key: dict(row) for key in features}, 裁决="通过")
        t.act()
        t.check(3)
        t.put(4, 探针={"F001": dict(输入="7", 预期="70")})
        driver = t.p / v.SCRIPTS[4]
        for fix in ["", "仅改变驱动"]:
            driver.write_text(PREFIX + SYSTEM, encoding="utf8")
            before = stage.snapshot(t.p)
            with patch.object(sys, "platform", "darwin"), patch.object(sys, "executable", "/a"), \
                    patch.object(guard, "_system_identity", return_value=OTHER.decode().strip()), \
                    patch.object(subprocess, "Popen", side_effect=AssertionError("launch")) as launch:
                with self.assertRaisesRegex(ValueError, "反复启动"):
                    t.act("run", fix)
                launch.assert_not_called()
            self.assertEqual(stage.snapshot(t.p), before)
            if not fix:
                t.script(4, "print({'F001':'wrong'})")
                t.act("run")
        history = v.history(4)
        old = v.read(stage.snapshot(t.p), history)
        self.assertEqual(len(old), 1)
        self.assertFalse(old[0]["通过"])
        t.script(4, "print({'F001':str(7*10)})")
        t.act("run", "修正计算")
        t.check(4)
        runs = v.read(stage.snapshot(t.p), history)
        self.assertEqual(runs[:-1], old)
        self.assertEqual(runs[-1]["复测自"], stage.digest(old[0]))
