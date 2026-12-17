"""Client and interactive-product regressions from a clean installation."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rae
import verified as v


class Detection(unittest.TestCase):
    def setUp(self):
        self.info = dict(
            cwd=str(ROOT),
            projectRoot=str(ROOT),
            projectTrusted=True,
            projectInstructions=[
                dict(
                    path=str(ROOT / "AGENTS.md"), scope="project", fileType="agents_md"
                )
            ],
            skills=[
                dict(name=k.name, source=dict(type="project", path=str(k / "SKILL.md")))
                for k in (ROOT / ".agents/skills").glob("rae-*")
            ],
        )

    def test_project_only(self):
        self.assertTrue(rae.grok_diagnostics(self.info)["就绪"])
        self.info["projectInstructions"][0]["scope"] = "global"
        self.assertFalse(rae.grok_diagnostics(self.info)["就绪"])

    def test_stale_and_untrusted(self):
        for key, val in [
            ("projectTrusted", False),
            ("projectTrusted", "true"),
            ("projectRoot", str(ROOT.parent)),
            ("cwd", ""),
            ("skills", []),
        ]:
            self.assertFalse(rae.grok_diagnostics({**self.info, key: val})["就绪"])

    def test_native_spelling(self):
        # On case-insensitive systems Grok calls AGENTS.md Agents.md.
        path = ROOT / "Agents.md"
        self.info["projectInstructions"][0]["path"] = str(path)
        self.assertEqual(
            rae.grok_diagnostics(self.info)["就绪"],
            path.exists() and path.samefile(ROOT / "AGENTS.md"),
        )

    def test_other_copy(self):
        self.info["skills"][0]["source"]["path"] = str(ROOT.parent / "SKILL.md")
        self.assertFalse(rae.grok_diagnostics(self.info)["就绪"])


class Interface(unittest.TestCase):
    def setUp(self):
        self.f = {
            v.card(1): json.dumps({"产品形态": "网页"}),
            v.card(2): json.dumps(
                {
                    "功能": {
                        "F001": {
                            "优先级": "P0",
                            "证据等级": "实测",
                            "样本": {"正常": {"输入": "item 21"}},
                        }
                    }
                }
            ),
        }

    def test_text_response_not_ui(self):
        for text in [
            "页面:Local",
            "<code>&lt;button&gt;</code>",
            "<button disabled>no</button>",
            "<input type=hidden>",
            '<script>"<button>"</script>',
        ]:
            with self.assertRaises(ValueError):
                v.check_page(text)
        v.check_page("<main><textarea></textarea><button>Save</button></main>")

    def test_receipts(self):
        self.assertTrue(v.ui_gaps(self.f))
        r = dict(
            输入="item 21",
            操作="添加并刷新",
            原版=dict(操作前="empty", 操作后="item 21", 重开="item 21"),
            本方=dict(操作前="empty", 操作后="item 21", 重开="item 21"),
        )

        def report():
            return v.ui_gaps(
                {**self.f, v.card(6): json.dumps({"界面对照": {"F001": r}})}
            )

        self.assertFalse(report())
        for k, bad in [
            ("输入", "item 22"),
            ("本方", r["原版"] | {"操作后": "empty"}),
            ("原版", r["原版"] | {"重开": "error"}),
        ]:
            old = r[k]
            r[k] = bad
            self.assertTrue(report())
            r[k] = old
