import hashlib, json, tempfile, unittest
from pathlib import Path
import rae
import continuity as c


class Brief(unittest.TestCase):
    def test_isolate_only_daily_view(self):
        import contextlib, io
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root/c.CATALOG
            path.parent.mkdir()
            (root/'tests').mkdir()
            (root/'tests/a').write_bytes(b'ok')
            good = dict(来源='A',适用='导入',例外='空表',方法='验列',版本='1',证据='tests/a',
                        复验='实测',撤回='退回',状态='已复验',sha256=hashlib.sha256(b'ok').hexdigest())
            for bad in (dict(sha256='wrong'), dict(证据='tests/absent'), dict(证据='../bad'), dict(版本='')):
                rows = dict(I001=dict(good,方法='BAD',**bad), I002=good,
                            I003=dict(good,状态='已撤回'), I004=dict(good,状态='候选'))
                path.write_text(json.dumps(rows))
                with contextlib.redirect_stdout(io.StringIO()) as stream:
                    c.brief(root)
                self.assertIn('I001 待核',stream.getvalue())
                self.assertIn('I002',stream.getvalue())
                self.assertNotRegex(stream.getvalue(),'BAD|I003|I004')
                with self.assertRaises((OSError,ValueError)):
                    c.catalog(root)
            for raw in ('[]','{','{"I001":1,"I001":2}','{"I001":{"k":1,"k":2}}'):
                path.write_text(raw)
                with self.assertRaises(ValueError):
                    c.brief(root)
