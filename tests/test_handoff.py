from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".agents/skills/rae-app-build/scripts/project.py"


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "04 复刻项目总站"
        self.base.mkdir()

    def invoke(self, action, name="demo"):
        return subprocess.run([sys.executable, str(SCRIPT), action, name],
                              cwd=self.root, capture_output=True, text=True).returncode

    def test_resume(self):
        self.assertEqual(self.invoke("init"), 0)
        self.assertEqual(self.invoke("check"), 1)
        project = self.base / "demo"
        docs = list(project.rglob("*.md"))
        self.assertEqual(len(docs), 14)
        for path in docs:
            path.write_text(path.read_text().replace("待填写", "独立样例"), encoding="utf8")
        self.assertEqual(self.invoke("init"), 0)
        data = project / "01 产品需求/功能清单.json"
        data.write_bytes((ROOT/"02 应用复刻与开发/功能模板.json").read_bytes())
        self.assertEqual(self.invoke("refresh"), 0)
        self.assertIn("待人工 1", (project/"00 项目管理/当前进度.md").read_text())
        self.assertEqual(self.invoke("check"), 0)
        (project / "05 测试与验收/验收记录.md").unlink()
        self.assertEqual(self.invoke("check"), 1)
        self.assertFalse((project / "05 测试与验收/验收记录.md").exists())

    def test_boundary(self):
        self.assertNotEqual(self.invoke("init", "../escape"), 0)
        try:
            (self.base / "demo").symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest('native symlinks unavailable')
        self.assertNotEqual(self.invoke("init"), 0)
        self.assertFalse((self.root / "README.md").exists())

    def test_links(self):
        for path in [ROOT / "README.md", ROOT / "AGENTS.md", *ROOT.glob("0*/*/README.md"),
                     *ROOT.glob("0*/README.md"), *ROOT.glob(".agents/skills/*/SKILL.md")]:
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf8")):
                if "://" not in link and not link.startswith("#"):
                    self.assertTrue((path.parent / unquote(link)).exists(), (path, link))

    def test_routes(self):
        loader = ROOT / ".agents/skills/rae-app-teardown/scripts/load.py"
        for mode, expected in {"build":["project-orchestrator","app-build"], "product":[], "business":["business-analysis"],
                               "find":["project-discovery"], "both":["project-discovery","business-analysis"]}.items():
            text = subprocess.check_output([sys.executable, str(loader), mode], text=True)
            self.assertEqual(text.splitlines()[-1].split()[2:], ["rae-app-teardown"] + ["rae-"+s for s in expected])
            if mode == "build":
                for filename in ["SKILL.md", "references/tools.md"]:
                    self.assertIn((SCRIPT.parents[1] / filename).read_text(encoding="utf8"), text)

    def test_product_inference(self):
        loader = ROOT / ".agents/skills/rae-app-teardown/scripts/load.py"
        text = subprocess.check_output([sys.executable, "-B", "-X", "utf8", str(loader), "product"],
                                       encoding="utf8")
        checks = text.split("## 仅拆解时的简短自查\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("仅当从有限样本归纳通用规则时", checks)
        self.assertIn("能推翻", checks)
        self.assertLess(checks.index("各自预测"), checks.index("再在授权范围内核对"))
        self.assertIn("反例就收窄结论", checks)
        self.assertIn("无法区分或不能实测", checks)
        self.assertIn("不据此断定内部实现", checks)
