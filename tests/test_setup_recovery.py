import json
import tempfile
import unittest
from pathlib import Path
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
