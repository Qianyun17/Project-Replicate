import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import rae


class SetupRecovery(unittest.TestCase):
    def test_missing_git_invalidates_old_success(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory).resolve() / "receipt.json"
            receipt.write_bytes(rae.dump({"方法": "old", "本机自检通过": 114, "失败": []}))
            with patch.object(rae, "INSTALL", receipt), patch.object(rae.shutil, "which", return_value=None):
                with self.assertRaisesRegex(ValueError, "需要 Git"):
                    rae.setup()
            pending = json.loads(receipt.read_bytes())
            self.assertIsNone(pending["方法"])
            self.assertNotIn("本机自检通过", pending)
            self.assertNotIn("失败", pending)
            self.assertEqual(pending["状态"], "自检失败")
            for term in ("需要 Git", "git-scm.com/downloads", "原文件夹", "继续安装", "复查"):
                self.assertIn(term, pending["原因"])

    def test_write_denied_before_receipt(self):
        import contextlib
        import io
        error = io.StringIO()
        with patch("sys.argv", ["rae.py", "setup"]), patch.object(
            rae, "single_writer", side_effect=PermissionError("fixture")
        ), contextlib.redirect_stderr(error):
            with self.assertRaises(PermissionError):
                rae.main()
        for term in ("打开文件夹", "仅允许该目录", "继续安装", "自检"):
            self.assertIn(term, error.getvalue())

    def test_drift_separates_previous_browser_and_results(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory).resolve() / "receipt.json"
            old = {"快照": "old", "浏览器": {"结论": "通过"}}
            receipt.write_bytes(rae.dump({**old, "方法": "old", "本机自检通过": 114}))
            with patch.object(rae, "INSTALL", receipt), patch.object(rae, "installation", return_value="drift"):
                with self.assertRaisesRegex(ValueError, "摘要不一致"):
                    rae.setup()
            failed = json.loads(receipt.read_bytes())
            self.assertEqual(failed["状态"], "自检失败")
            self.assertIsNone(failed["方法"])
            self.assertFalse({"本机自检通过", "快照", "浏览器", "失败"} & failed.keys())
            self.assertEqual(failed["上次浏览器记录"], old)
            history, = (receipt.parent / "rae-history").glob("*.json")
            self.assertEqual(json.loads(history.read_bytes()), failed)


class SetupSelftests(unittest.TestCase):
    def test_child_python_inherits_utf8_only_during_installation_tests(self):
        def child():
            for flags in ((), ("-I", "-X", "utf8"), ("-E", "-X", "utf8")):
                with self.subTest(flags=flags):
                    output = subprocess.check_output(
                        [sys.executable, "-B", *flags, "-c",
                         "import sys; print(sys.flags.utf8_mode); print(chr(0x2011))"]
                    )
                    self.assertEqual(output.decode("utf-8").splitlines(), ["1", chr(0x2011)])

        suite = unittest.TestSuite([unittest.FunctionTestCase(child)])
        with (patch.dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="ascii"),
              patch.object(sys, "stderr", io.StringIO()),
              patch.object(unittest.defaultTestLoader, "discover", return_value=suite)):
            result = rae.run_setup_tests()
            self.assertTrue(result.wasSuccessful(), sys.stderr.getvalue())
            self.assertEqual(os.environ["PYTHONUTF8"], "0")
            self.assertEqual(os.environ["PYTHONIOENCODING"], "ascii")

    def test_expected_symlink_skips_do_not_skip_native_windows_launcher(self):
        asset = "test_post_assets.PostAssets.test_link_to_other_project_does_not_supply_source"
        tool = "test_tool_flow.ToolFlow.test_rejects_scope_and_does_not_read_symlink_or_invoke_unauthorized_host"
        launcher = "test_launch14.LauncherTest.test_windows_cmd_native_args_stdin_streams_and_restart"
        reason = "Windows symlink creation denied (winerror 1314)"
        with patch.object(rae, "os", SimpleNamespace(name="nt")):
            for test in (asset, tool):
                self.assertTrue(rae.optional_skip(test, reason))
                self.assertFalse(rae.optional_skip(test, "native symlinks unavailable"))
            self.assertFalse(rae.optional_skip(asset, "当前运行环境不能创建符号链接"))
            self.assertFalse(rae.optional_skip(tool, "symlink creation unavailable"))
            self.assertFalse(rae.optional_skip(launcher, reason))
            self.assertFalse(rae.optional_skip(launcher, "原生 Windows cmd 在当前系统不可用"))
        with patch.object(rae, "os", SimpleNamespace(name="posix")):
            self.assertFalse(rae.optional_skip(asset, reason))

    def test_symlink_fixtures_skip_only_windows_symlink_privilege_error(self):
        import test_post_assets
        import test_tool_flow

        asset = "test_link_to_other_project_does_not_supply_source"
        tool = "test_rejects_scope_and_does_not_read_symlink_or_invoke_unauthorized_host"
        fixtures = ((test_post_assets, test_post_assets.PostAssets, asset),
                    (test_tool_flow, test_tool_flow.ToolFlow, tool))
        cases = (("nt", 1314, unittest.SkipTest), ("nt", 5, OSError), ("posix", 1314, OSError))
        for module, test_case, method in fixtures:
            case = test_case(method)
            case.setUp()
            self.addCleanup(case.doCleanups)
            test = getattr(case, method)
            for system, code, expected in cases:
                with self.subTest(fixture=case.id(), system=system, code=code):
                    failure = OSError("fixture")
                    failure.winerror = code
                    with (patch.object(module, "os", SimpleNamespace(name=system)),
                          patch.object(Path, "symlink_to", side_effect=failure)):
                        with self.assertRaises(expected) as caught:
                            test()
                        if expected is unittest.SkipTest:
                            self.assertEqual(str(caught.exception), "Windows symlink creation denied (winerror 1314)")
                        else:
                            self.assertIs(caught.exception, failure)


class InstallationGeneration(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.receipt = Path(directory.name).resolve() / "receipt.json"
        self.enterContext(patch.object(rae, "INSTALL", self.receipt))
        self.enterContext(patch.object(rae, "run_setup", self.finish))

    @staticmethod
    def finish(client, generation=None):
        return rae.record_install("same", "", True, 1, [], [], client, generation)

    def test_repeat_and_clean_install(self):
        first = rae.setup()
        self.assertRegex(first["安装代号"], "^[0-9a-f]{32}$")
        self.assertEqual(rae.setup(), first)
        self.receipt.unlink()
        second = rae.setup()
        self.assertNotEqual(first.pop("安装代号"), second.pop("安装代号"))
        self.assertEqual(first, second)

    def test_legacy_interrupt_failure_and_retry(self):
        old = {"快照": "same", "浏览器": {"结论": "通过"}}
        self.receipt.write_bytes(rae.dump(old))
        with patch.object(rae, "run_setup", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, rae.setup)
        pending = json.loads(self.receipt.read_bytes())
        self.assertEqual(pending["上次浏览器记录"], old)
        write = rae.write

        def interrupt(path, data):
            if data["状态"] == "方法自检通过":
                raise OSError("write")
            write(path, data)

        with patch.object(rae, "write", interrupt):
            self.assertRaises(OSError, rae.setup)
        failed = json.loads(self.receipt.read_bytes())
        self.assertEqual(failed["状态"], "自检失败")
        self.assertIsNone(failed["方法"])
        self.assertEqual(failed["安装代号"], pending["安装代号"])
        final = rae.setup()
        self.assertEqual(final["安装代号"], pending["安装代号"])
        self.assertEqual(final["浏览器"], old["浏览器"])

    def test_bad_or_unreadable_receipt_not_replaced(self):
        for raw in [b'[]', b'{', b'{"secret":0,"secret":1}'] + [
                rae.dump({"安装代号": v}) for v in (None, 1, "", "A"*32, "a"*33)]:
            self.receipt.write_bytes(raw)
            with self.assertRaises(ValueError) as error:
                rae.setup()
            self.assertNotIn("secret", str(error.exception))
            self.assertEqual(self.receipt.read_bytes(), raw)
        with patch.object(Path, "read_bytes", side_effect=PermissionError):
            self.assertRaises(PermissionError, rae.setup)
        self.assertEqual(self.receipt.read_bytes(), raw)

    def test_changed_pending_not_overwritten(self):
        replacement = rae.dump({"安装代号": "b"*32})

        def replace(client, generation=None):
            self.receipt.write_bytes(replacement)
            return self.finish(client, generation)

        with patch.object(rae, "run_setup", replace):
            self.assertRaises(ValueError, rae.setup)
        self.assertEqual(self.receipt.read_bytes(), replacement)
