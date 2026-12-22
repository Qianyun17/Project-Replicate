import hashlib
import json
from pathlib import Path
import sys
import unittest
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'.agents/skills/rae-app-build/scripts'))
import usable as u


class Delivery(unittest.TestCase):
    def setUp(self):
        self.entry = '07 成品与交付/app.py'
        self.files = {'README.md': u.LABEL+' 原版一致性未签收 限制 '+self.entry, self.entry:'print(7)'}
        self.plan = dict(类型=u.LABEL, 项目='Demo', 入口=self.entry, 启动='7', 重开='7', 功能={'F001':'7'})
        self.rows = {k:dict(操作='启动程序', 实得='7', 退出码=0, 原件摘要=hashlib.sha256(b'7\n').hexdigest())
                     for k in ['启动','F001','重开']}

    def pack(self):
        proof = json.dumps(dict(项目='Demo', 入口=self.entry, 版本=u.fingerprint(self.files), 读数=self.rows))
        return {**self.files, u.PROOF:proof, u.RECORD:json.dumps(dict(self.plan, 实测摘要=hashlib.sha256(proof.encode()).hexdigest()))}

    def test_local_originals(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            for key, row in self.rows.items():
                data = key.encode()
                (base/(key+'.bin')).write_bytes(data)
                row['原件摘要'] = hashlib.sha256(data).hexdigest()
            after = self.pack()
            self.assertEqual(set(u.check_originals('Demo', {}, after, False, base)['逐件摘要相符']), set(self.rows))
            proof = base/'重开.bin'
            proof.write_bytes(b'F001')
            with self.assertRaises(ValueError):
                u.check_originals('Demo', {}, after, False, base)
            proof.unlink()
            with self.assertRaises(ValueError):
                u.check_originals('Demo', {}, after, False, base)

    def test_scope(self):
        old = self.pack()
        self.assertIn('未签收', u.validate('Demo', {}, old, False))
        for name, before, patch, paused in [
            ('Other',{}, {},False), ('Demo',{}, {}, True), ('Demo',{u.stage.STATE:'{}'}, {},False),
            ('Demo',{}, {self.entry:'print(9)'},False), ('Demo',{}, {u.PROOF:'{}'},False),
            ('Demo',{}, {u.stage.STATE:'{}'},False)]:
            with self.assertRaises(ValueError):
                u.validate(name,before,{**old,**patch},paused)
        self.plan['功能']['F002']='7'
        self.rows['F002']=self.rows['F001']
        new=self.pack()
        u.validate('Demo',old,new,False)
        with self.assertRaises(ValueError):
            u.validate('Demo',new,old,False)

    def test_rehashed(self):
        for path, body in [('.env','key'),('a.txt','password=secretword'),(u.stage.HOLD,'暂停'),
                           ('00 项目管理/接手核对.md','用户撤回此任务')]:
            self.files[path]=body
            with self.assertRaises(ValueError):
                u.validate('Demo',{},self.pack(),False)
            del self.files[path]
        del self.files[self.entry]
        with self.assertRaises(ValueError):
            u.validate('Demo',{},self.pack(),False)

    def test_readings(self):
        for field,value in [('实得','8'),('退出码',False),('退出码',1),('操作',''),('原件摘要','')]:
            original=self.rows['F001'][field]
            self.rows['F001'][field]=value
            with self.assertRaises(ValueError):
                u.validate('Demo',{},self.pack(),False)
            self.rows['F001'][field]=original
        del self.rows['重开']
        with self.assertRaises(ValueError):
            u.validate('Demo',{},self.pack(),False)
