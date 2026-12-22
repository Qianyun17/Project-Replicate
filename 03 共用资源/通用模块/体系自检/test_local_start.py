"""Private Python preview launcher, without activating or publishing a release."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from zipfile import ZipFile

import test_workflow as base
import delivery as d
import stage as s


class LocalStart(unittest.TestCase):
    setUp = base.Local.setUp
    entry = s.CODE + '启动 测试.py'

    def package(self, conflict=False):
        files = {self.entry: b"""import os,sys,json
print(json.dumps([sys.argv[1:], sys.stdin.read(), os.getpid(), sys.executable]))
print('marker',file=sys.stderr)
sys.exit(7 if 'fail' in sys.argv else 0)
""", **d.launchers('python', self.entry)}
        if conflict:
            files['localstart.cmd'] = b'conflict'
        meta = {'项目':self.p.name, '类型':'python', '入口':self.entry,
                '文件':{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}
        path = Path('local.zip')
        with ZipFile(path,'w') as archive:
            archive.writestr(d.MANIFEST,json.dumps(meta))
            for name, data in files.items():
                archive.writestr(name,data)
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def test_local_install(self):
        z, h = self.package()
        command = [sys.executable,'-B','-X','utf8',str(Path(d.__file__).with_name('workflow.py')),
                   'install','--input',str(z),'--sha',h,'--local-python']
        proc = subprocess.run(command,capture_output=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertNotIn(sys.executable.encode(),proc.stdout)
        result = json.loads(proc.stdout)
        root = Path(result['新目录'])
        app = (root / result['本机启动']).absolute()
        data = app.read_bytes()
        self.assertIn(sys.executable.encode(),data)
        self.assertEqual(hashlib.sha256(z.read_bytes()).hexdigest(),h)
        with ZipFile(z) as archive:
            self.assertNotIn(app.name,archive.namelist())
            for name in json.loads(archive.read(d.MANIFEST))["文件"]:
                self.assertEqual((root/name).read_bytes(),archive.read(name))
        with self.assertRaises(FileExistsError):
            d.install(z,h,True,local_python=True)
        self.assertEqual(app.read_bytes(),data)
        def run(*args):
            return subprocess.run([str(app),*args],input='雪'.encode(),capture_output=True,timeout=15)
        pids = set()
        for args, code in [(['a & b','','中文'],0),(['fail'],7)]:
            r=run(*args)
            self.assertEqual(r.returncode,code,r.stderr)
            argv,text,pid,exe=json.loads(r.stdout)
            self.assertEqual((argv,text,exe),(args,'雪',sys.executable))
            self.assertEqual(r.stderr.splitlines(),[b'marker'])
            pids.add(pid)
        self.assertEqual(len(pids),2)
        (root/self.entry).write_text('print(123)')
        bad=run()
        self.assertNotEqual(bad.returncode,0)
        self.assertEqual(bad.stdout,b'')

    def test_reject(self):
        with self.assertRaisesRegex(ValueError,'Python 包'):
            d.local_launcher({'类型':'node'}, {})
        z,h=self.package()
        with self.assertRaises(ValueError):
            d.install(z,h,False,local_python=True)
        with self.assertRaises(ValueError):
            d.install(z,'0'*64,True,local_python=True)
        hold=self.p/s.HOLD
        hold.write_text('pause')
        with self.assertRaisesRegex(ValueError,'暂停'):
            d.install(z,h,True,local_python=True)
        self.assertFalse((d.OUT/h).exists())
        hold.unlink()
        z,h=self.package(True)
        with self.assertRaisesRegex(ValueError,'冲突'):
            d.install(z,h,True,local_python=True)
        self.assertFalse((d.OUT/h).exists())
