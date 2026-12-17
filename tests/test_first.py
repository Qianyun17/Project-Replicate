import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / ".agents/skills/rae-app-build/scripts")
)
import cycle
import first


class First(unittest.TestCase):
    def test_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            rows = first.ledger(home, 1, True)
            self.assertEqual(len(rows), 10)
            evidence = home / "result"
            evidence.write_bytes(b"ok")
            row = rows[0]
            row.update(
                状态="已复核", 证据="result", sha256=hashlib.sha256(b"ok").hexdigest()
            )
            (home / "1.json").write_text(json.dumps(row))
            self.assertEqual(first.ledger(home, 1, True)[0]["状态"], "已复核")
            evidence.write_bytes(b"changed")
            self.assertIn("失效", first.ledger(home)[0]["状态"])

    def test_stats(self):
        self.assertIsNone(first.stats([])["复用率"])
        data = first.stats(
            [dict(复用=True, 首次通过=False, 授权=[5, 7], 开始=1, 结束=10)]
        )
        self.assertEqual(data["授权"], [2, 12])
        self.assertEqual(data["周期秒"], 9)
        self.assertIsNone(data["返工"])

    def test_candidates(self):
        self.assertEqual(
            cycle.js_inventory("export async function read(x: string) {}")["names"],
            ["read"],
        )
        c = dict(
            免费=True, 开源=True, 许可="MIT", 名称="fixture", 依据="fixture", 覆盖=["A"]
        )
        self.assertEqual(
            first.plan(dict(需求=["A", "B"], 方案=[c, dict(c, 免费=False)]))[0]["缺口"],
            ["B"],
        )

    @unittest.skipUnless(os.getenv("RAE_BROWSER"), "Chrome, Playwright and Pillow")
    def test_map(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ("a", "b"):
                p = root / name
                p.mkdir()
                (p / "1.html").write_text(
                    '<a href="2.html">2</a><a href="private.html">X</a>'
                )
                (p / "2.html").write_text(
                    f'<button data-feature="{name}">{name}</button>'
                )
            r = first.compare(
                dict(
                    允许=["1.html", "2.html", "3.html"],
                    预算毫秒=5000,
                    原版=root / "a",
                    本方=root / "b",
                ),
                root / "out",
            )
            self.assertTrue((root / "out/diff-1.png").is_file())
            self.assertNotIn("private.html", r["地图"]["原版"])
            self.assertIn(["3.html", "本方", "未覆盖"], r["待修复或复核"])
            self.assertIn(["2.html", "功能", ["a"], ["b"]], r["待修复或复核"])

    def test_private_transfer(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            a = root / "a"
            b = root / "b"
            r = first.ledger(a, 0, True)[0]
            (a / "secret").write_bytes(b"private")
            r.update(
                证据="secret",
                状态="已复核",
                sha256=hashlib.sha256(b"private").hexdigest(),
            )
            (a / "1.json").write_text(json.dumps(r))
            package = first.transfer(a, "unit")
            self.assertNotIn("secret", str(package))
            self.assertIn(
                "待验证", first.transfer(b, "unit", package)["清单"][0]["状态"]
            )
            self.assertEqual(first.transfer(b, "unit", package)["保留本地需核对"], [1])
            with self.assertRaises(ValueError):
                first.transfer(b, "other", package)

    def test_rates(self):
        row = dict(
            确认=True,
            已测试=True,
            首次通过=True,
            方式="配置",
            验收="通过",
            开发="完成",
            人工="",
            模板="T",
            模板版本="1",
            证据="log",
        )
        data = first.stats([row, dict(row, 已测试=False, 验收="待验")])
        self.assertEqual(data["复用率"], 0.5)
        self.assertEqual(data["首次通过率"], 1)
