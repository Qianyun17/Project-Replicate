import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.agents/skills/rae-app-build/scripts'))
import local_web as web


class LocalWeb(unittest.TestCase):
    def setUp(self):
        self.files = {k:'示例' for k in web.REQUIRED}
        self.files['README.md'] = web.LABEL
        self.files[web.REPORT] = '原版未核及限制\n' + ''.join(
            '## '+s+'\n这里是合成测试记录，仅用于验证规则本身。\n' for s in web.STEPS)
        for n in range(20):
            self.files[f'04 程序源码/skills/{n}/SKILL.md']='test'
        for check in web.CHECKS:
            for ext in ('.py','.txt'):
                self.files['05 测试与验收/'+check+ext]='test'
        files=web.hashes(self.files)
        self.record=dict(类型=web.LABEL,文件=files,功能={f'F{i:03}':'程序对照' for i in range(114)},
                         草案=[f'R{i:03}' for i in range(85)],
                         实测={k:dict(退出码=0,输出=files['05 测试与验收/'+k+'.txt']) for k in web.CHECKS})
        self.files[web.RECORD]=json.dumps(self.record)

    def test_distinct(self):
        self.assertIn(web.LABEL,web.validate('Legacy',self.files,self.files,False))
        for name,before,paused in [('Other',{},False),('Legacy',self.files,True),('Legacy',{web.STATE:'{}'},False)]:
            with self.assertRaises(ValueError):
                web.validate(name,before,self.files,paused)

    def test_changes(self):
        for patch in [{'start.py':'changed'},{'.env':'private'},{web.STATE:'{}'}]:
            with self.assertRaises(ValueError):
                web.validate('Legacy',self.files,dict(self.files,**patch),False)
        for key in ('功能','草案'):
            with self.assertRaises(ValueError):
                web.validate('Legacy',self.files,dict(self.files,**{web.RECORD:json.dumps({**self.record,key:[]})}),False)

    def test_failed(self):
        self.record['实测']['检查网页']['退出码']=1
        self.files[web.RECORD]=json.dumps(self.record)
        with self.assertRaises(ValueError):
            web.validate('Legacy',self.files,self.files,False)
