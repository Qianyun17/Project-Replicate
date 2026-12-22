import json
from pathlib import Path
import unittest
from unittest.mock import patch
import test_verified as tv

v, s, rae = tv.v, tv.stage, tv.rae
ENTRY = '07 成品与交付/Units/start.py'
DRIVER = """import sys,json,subprocess
from pathlib import Path
assert not Path('04 程序源码').exists()
p=subprocess.run([sys.executable,'-IB','-X','utf8','start.py'],cwd='07 成品与交付/Units',capture_output=True,check=True)
print(json.dumps({'重开':p.stdout.decode().strip()}))
"""

class PackagedEntry(unittest.TestCase):
    def setUp(self):
        self.t = t = tv.RealRun()
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.finish()
        self.p = t.p
        self.old = s.snapshot(t.p)
        self.assertEqual(v.verdict(self.old)['有效阶段'], 7)
        self.entry = self.p / ENTRY
        self.entry.parent.mkdir()
        self.entry.write_bytes(b"print(90)")
        (self.entry.parent/'data.bin').write_bytes(b'\xff')
        self.t.put(7, 交付入口=ENTRY, 重开依据='原工具重启记录', 重开预期='90', 依据等级='实测')
        with (self.p/v.MANUAL).open('a', encoding='utf8') as f:
            f.write('\n交付入口 '+ENTRY+'\n')
        (self.p/v.SCRIPTS[7]).write_bytes(DRIVER.encode())

    def test_real_and_drift(self):
        self.assertTrue(self.t.act('run')[1])
        f = s.snapshot(self.p)
        self.assertEqual(v.verdict(f)['有效阶段'],7)
        self.assertEqual(self.t.act('status')[0]['启动'],ENTRY)
        for path in [ENTRY, '07 成品与交付/Units/data.bin']:
            for g in [dict(f,**{path:'altered'}),{k:t for k,t in f.items() if k!=path}]:
                self.assertEqual(v.verdict(g)['有效阶段'],6)
                with self.assertRaises(ValueError):s.transition(f,g)
        for suffix in ('.extra','.command'):
            self.assertEqual(v.verdict({**f,ENTRY+suffix:'x'})['有效阶段'],6)
        self.assertEqual(v.verdict({**f,'00 项目管理/笔记.md':'x'})['有效阶段'],7)
        self.assertEqual(v.verdict({k:t for k,t in f.items() if not k.startswith('07 ') or k==v.VERSION})['有效阶段'],6)
        self.assertEqual(v.verdict({**f,ENTRY.upper():'x'})['有效阶段'],6)

    def test_wrong_entry_and_retry(self):
        (self.p/v.SCRIPTS[7]).write_bytes(s.raw(self.old[v.SCRIPTS[7]]))
        self.assertFalse(self.t.act('run')[1])
        (self.p/v.SCRIPTS[7]).write_bytes(DRIVER.encode())
        self.entry.write_bytes(b'print(80)')
        self.assertFalse(self.t.act('run','改用交付入口')[1])
        self.entry.write_bytes(b'print(90)')
        self.assertTrue(self.t.act('run','修复包内程序')[1])
        self.assertEqual(v.verdict(s.snapshot(self.p))['有效阶段'],7)

    def test_wrong_manual_and_missing(self):
        (self.p/v.MANUAL).write_bytes(s.raw(self.old[v.MANUAL]))
        with self.assertRaises(ValueError):self.t.act('run')
        self.entry.unlink()
        with self.assertRaises(ValueError):self.t.act('run')

    def test_receipt_and_controls(self):
        self.assertTrue(self.t.act('run')[1])
        f = s.snapshot(self.p)
        for key in ('撤除对照','二次日志摘要','二次重开','交付入口','撤除交付入口','撤除成品'):
            records = v.read(f,v.history(7))
            del records[-1][key]
            self.assertEqual(v.verdict({**f,v.history(7):json.dumps(records)})['有效阶段'],6)
        for label in ('整包','入口'):
            for name in ('退出码','日志摘要','不匹配字段'):
                runs = v.read(f, v.history(7))
                del runs[-1]['撤除对照'][label][name]
                self.assertEqual(v.verdict({**f,v.history(7):json.dumps(runs)})['有效阶段'],6)
        self.assertEqual(v.verdict({**f, v.SCRIPTS[7]: DRIVER+' '})['有效阶段'],6)
        for path in ('../a', '/a', 'a:b', 'a\\b', './a', 'a//b'):
            with self.assertRaises(ValueError):
                v.delivery({**f,v.PACKAGE+path:'x'})
        with self.assertRaises(ValueError):
            v.delivery({**f, v.PACKAGE+'é':'a', v.PACKAGE+'e\u0301':'b'})

    def test_withdrawn_entry_only(self):
        driver = "from pathlib import Path\nimport json\nassert Path('07 成品与交付/Units/data.bin').exists()\nprint(json.dumps({'重开':'90'}))"
        (self.p/v.SCRIPTS[7]).write_bytes(driver.encode())
        self.assertFalse(self.t.act('run')[1])
        last = v.read(s.snapshot(self.p),v.history(7))[-1]
        self.assertEqual(last['撤除成品'],'不能通过')
        self.assertEqual(last['撤除交付入口'],'仍通过')

    def test_timeout_and_drift(self):
        with patch.object(rae,'package_run',side_effect=[(0,{'重开':'90'},'1'*64)]*2+[(None,{},''),(1,{},'')]):
            self.assertFalse(self.t.act('run')[1])
        self.entry.write_bytes(b'print(90)\n')
        def change(*_):
            self.entry.write_bytes(b'print(80)')
            return 0,{'重开':'90'},'2'*64
        prior = (self.p/v.history(7)).read_bytes()
        with patch.object(rae,'package_run',side_effect=change), self.assertRaises(ValueError):
            self.t.act('run','再次核对')
        self.assertEqual(prior,(self.p/v.history(7)).read_bytes())

    def test_links(self):
        try:
            self.entry.with_name('link').symlink_to(self.entry.resolve())
        except OSError as exc:
            if getattr(exc, 'winerror', None) == 1314:
                self.skipTest('native symlinks unavailable')
            raise
        with self.assertRaises(ValueError):
            self.t.act('run')
