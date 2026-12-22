import hashlib
from pathlib import Path
import unittest
from zipfile import ZipFile

import test_packaged_entry as fixture
import delivery

s, v = fixture.s, fixture.v


class Preview(unittest.TestCase):
    def test_project_and_preview(self):
        c = fixture.PackagedEntry()
        self.addCleanup(c.doCleanups)
        c.setUp()
        self.assertTrue(c.t.act("run")[1])
        files = s.snapshot(c.p)
        entry = v.read(files, v.card(5))["入口文件"]
        config = dict(入口=entry, 类型="python", 文件=[entry])
        with self.assertRaises(ValueError):
            delivery.pack(c.p, files, dict(入口=fixture.ENTRY, 类型="python", 文件=[fixture.ENTRY]))
        pack = delivery.pack(c.p, files, config)
        self.assertEqual(pack["入口"], entry)
        with ZipFile(pack["包"]) as z:
            self.assertNotIn(fixture.ENTRY, z.namelist())
            self.assertEqual(z.read(v.VERSION), files[v.VERSION].encode())
            for name in ("README.md", v.MANUAL):
                notice, body = z.read(name).split(b"\n---\n\n", 1)
                self.assertIn(entry, notice.decode())
                self.assertIn("未包含 07 成品入口", notice.decode())
                self.assertEqual(body, (c.p/name).read_bytes())
            for name, raw in delivery.launchers("python", entry).items():
                self.assertEqual(z.read(name), raw)
        self.assertEqual(s.snapshot(c.p), files)

    def test_source_only(self):
        t = fixture.tv.RealRun()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.finish()
        files = s.snapshot(t.p)
        entry = v.read(files, v.card(5))["入口文件"]
        pack = delivery.pack(t.p, files, dict(入口=entry, 类型="python", 文件=[entry]))
        with ZipFile(pack["包"]) as z:
            for name in ("README.md", v.MANUAL):
                self.assertEqual(z.read(name), files[name].encode())

    def test_legacy_install(self):
        import json
        import tempfile
        import os
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        board = Path(s.BOARD_HOLDS)
        board.parent.mkdir()
        board.write_text("{}")
        path = Path("legacy.zip")
        entry = s.CODE + "app.py"
        data = {entry: b"print(1)", **delivery.launchers("python", entry)}
        def digest(raw):
            return hashlib.sha256(raw).hexdigest()
        manifest = dict(入口=entry, 类型="python", 项目="Units", 文件={k:digest(b) for k,b in data.items()})
        with ZipFile(path, "w") as z:
            z.writestr(delivery.MANIFEST, json.dumps(manifest))
            for name, raw in data.items():
                z.writestr(name, raw)
        result = delivery.install(path, digest(path.read_bytes()))
        self.assertEqual(result["入口"], entry)
        self.assertIn("预览", result["用途"])
        self.assertIn("尚未运行", result["完整性"])
