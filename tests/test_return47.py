"""Check what the controller actually loads, independently of behavioral trials."""
from pathlib import Path
import subprocess
import sys
import unittest


class ReturnGuide(unittest.TestCase):
    def test_review_handoff(self):
        root = Path(__file__).resolve().parents[1]
        loader = root / ".agents/skills/rae-app-teardown/scripts/load.py"
        build = subprocess.check_output([sys.executable, "-B", "-X", "utf8", str(loader), "build"],
                                        cwd=root).decode("utf-8")
        for guide in (build, (root / "AGENTS.md").read_text(encoding="utf-8")):
            self.assertIn("即使阶段通过", guide)
            self.assertIn("随退件交回问题号、最新修订和复验范围", guide)
            self.assertIn("纯维护或文书歧义不当作产品故障", guide)
        self.assertIn("同件不重记", build)
        self.assertIn("新问题才 add", build)
        self.assertIn("写后立即用 history", build)
