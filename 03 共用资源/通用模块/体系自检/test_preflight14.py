from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/".agents/skills/rae-app-build/scripts"))
import preflight


class Preflight(unittest.TestCase):
    def test_live_root(self):
        root = Path(__file__).resolve().parents[3]
        r = preflight.inspect(root)
        self.assertTrue(all(r["通用必需"].values()))
        self.assertNotIn(str(root), json.dumps(r, ensure_ascii=False))
        self.assertIn("Git可启动", r["按需"])

    def test_windows_launcher_uses_available_python_311(self):
        found = {"cmd": "cmd.exe", "py": "py.exe", "python": "python.exe"}
        probe = "import sys; sys.exit(sys.version_info < (3, 11))"
        with patch.object(preflight.platform, "system", return_value="Windows"), \
             patch.object(preflight.shutil, "which", side_effect=found.get), \
             patch.object(preflight.subprocess, "run") as run:
            def simulated_exit(argv, **options):
                return preflight.subprocess.CompletedProcess(argv, int(argv[0] == "py.exe"))

            run.side_effect = simulated_exit
            report = preflight.inspect(Path.cwd(), "teardown", ["windows-launcher"])
            self.assertFalse(report["需用户补齐"])
            self.assertEqual([call.args[0] for call in run.call_args_list], [
                ["py.exe", "-3", "-ISB", "-c", probe],
                ["python.exe", "-ISB", "-c", probe],
            ])
            run.reset_mock()
            found.pop("py")
            report = preflight.inspect(Path.cwd(), "teardown", ["windows-launcher"])
            self.assertFalse(report["需用户补齐"])
            self.assertEqual([call.args[0][0] for call in run.call_args_list], ["python.exe"])
            found.pop("python")
            report = preflight.inspect(Path.cwd(), "teardown", ["windows-launcher"])
            self.assertIn("Windows cmd 与 Python 3.11+ 启动能力", report["需用户补齐"])

    def test_readonly_and_dependencies_missing(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[3]) as name:
            with patch.object(preflight.tempfile, "NamedTemporaryFile", side_effect=AssertionError), \
                 patch.object(preflight.shutil, "which", return_value=None):
                r = preflight.inspect(name, "teardown")
            self.assertFalse(list(Path(name).iterdir()))
            self.assertFalse(r["按需"]["Git可启动"])
            self.assertFalse(r["按需"]["Node命令可定位"])
            self.assertFalse(r["需用户补齐"])
            self.assertFalse(preflight.inspect(Path(name)/"absent")["通用必需"]["目录可读"])

    def test_windows_native_paths_without_path(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)), \
                patch.dict(preflight.os.environ, LOCALAPPDATA=tmp), patch.object(preflight.shutil, "which", return_value=None):
            for cmd, rel in (("grok", ".grok/bin/grok.exe"), ("agy", "agy/bin/agy.exe")):
                self.assertFalse(preflight.vendor_command(cmd, "Windows"))
                tool = Path(tmp) / rel
                tool.parent.mkdir(parents=True)
                tool.touch(mode=0o700)
                self.assertTrue(preflight.vendor_command(cmd, "Windows"))
                self.assertFalse(preflight.vendor_command(cmd, "Linux"))

    def test_web_needs_a_driver_and_its_runtime(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(preflight, "chrome_available", return_value=True), \
             patch.object(preflight, "installed", return_value=False) as installed, \
             patch.object(preflight.shutil, "which", return_value=None) as which:
            package = Path(tmp) / "node_modules/playwright"
            package.mkdir(parents=True)
            (package / "package.json").write_text('{"name":"playwright"}')
            def missing():
                return preflight.inspect(tmp, "teardown", ["web"])["需用户补齐"]
            self.assertTrue(missing())
            (package / "index.js").touch()
            self.assertEqual(missing(), ["Node.js"])
            installed.return_value = True
            self.assertEqual(missing(), [])
            installed.return_value = False
            which.side_effect = lambda name: "node" if name == "node" else None
            self.assertEqual(missing(), [])
            (package / "index.js").unlink()
            self.assertTrue(missing())

    def test_existing_environment_precedes_install_advice(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(preflight, "chrome_available", return_value=True), \
             patch.object(preflight, "git_available", return_value=True), \
             patch.object(preflight, "installed", return_value=False), \
             patch.object(preflight.subprocess, "run", side_effect=AssertionError), \
             patch.dict(preflight.os.environ, LOCALAPPDATA=tmp):
            root = Path(tmp)
            for system, location in (("Windows", "ProjectReplicate/tools/venv/Scripts/python.exe"),
                                     ("Darwin", ".venv/bin/python")):
                with patch.object(preflight.platform, "system", return_value=system):
                    def check():
                        return preflight.inspect(root, "teardown", ["web"])
                    self.assertFalse(check()["隔离环境待核"])
                    exe = root / location
                    exe.parent.mkdir(parents=True)
                    exe.touch(mode=0o700)
                    r = check()
                    self.assertTrue(r["隔离环境待核"])
                    self.assertNotIn(tmp, json.dumps(r, ensure_ascii=False))
                    self.assertFalse(r["通用必需"]["Playwright（Python 或项目 JS）"])
                    self.assertIn("先核实", next(iter(r["补齐建议"].values())))
                    self.assertFalse(preflight.inspect(root, "teardown")["隔离环境待核"])

    def test_python_minimum_on_handoff(self):
        import checks
        for version, expected in (((3, 10), False), ((3, 11), True)):
            with self.subTest(version=version), patch.object(sys, 'version_info', version):
                doctor = preflight.inspect(Path.cwd(), 'teardown')['通用必需']
                project = checks.environment({})
                self.assertEqual(doctor['Python 3.11+'], expected)
                self.assertEqual(project['工具']['Python 3.11+'], expected)
                self.assertEqual(any('3.11' in s for s in project['引导']), not expected)

    def test_current_python_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = str(Path(tmp) / 'private' / 'python')
            alias = 'python%d.%d' % sys.version_info[:2]
            def lookup(name):
                return exe if name == alias else str(Path(tmp) / 'old' / name)
            with patch.object(sys, 'executable', exe), patch.object(preflight.shutil,'which',side_effect=lookup):
                self.assertEqual(preflight.current_python(),alias)
            with patch.object(sys,'executable',exe), patch.object(preflight.shutil,'which',return_value=None):
                self.assertIsNone(preflight.current_python())

    def test_alias_requires_same_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'other').mkdir()
            exe=root/'python3'
            exe.touch()
            alias='python%d.%d' % sys.version_info[:2]
            local=root/alias
            foreign=root/'other'/alias
            local.hardlink_to(exe)
            foreign.hardlink_to(exe)
            with patch.object(sys,'executable',str(exe)):
                for candidate,expected in ((local,alias),(foreign,None)):
                    with patch.object(preflight.shutil,'which',side_effect=lambda n: str(candidate) if n==alias else None):
                        self.assertEqual(preflight.current_python(),expected)
