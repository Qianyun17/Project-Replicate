from pathlib import Path
from unittest.mock import patch
import unittest
import copy
import os
import test_verified as base
import dispatch
import feature_trial
import rae
from test_verified import v, stage as s

PATHS = {'F001': 'app.py', 'F002': 'second.py'}
COMMON = 'common.py'
DRIVER = """import os
def run(key):
    name = {'F001':'app','F002':'second'}[key]
    try:
        units = __import__(name).units
    except ModuleNotFoundError as e:
        if e.name != name: raise
        return {'不可用':'目标实现缺失'}
""" + '\n'.join('    '+line for line in base.MEASURE.splitlines()[1:]) + """
    return measure()
keys = [os.environ['RAE_FEATURE']] if 'RAE_FEATURE' in os.environ else ['F001','F002']
print({k:run(k) for k in keys})
"""


def prepare(t):
    features = t.prepare_two(count=2)
    row = {k:'test '+k for k in v.spec.DESIGN}
    t.put(3, 方案={k:dict(row, 实现位置=s.CODE+PATHS[k]+'\n'+s.CODE+COMMON, 规划说明='') for k in features}, 裁决='通过')
    t.act()
    t.check(3)
    t.put(4, 探针={'F001':dict(输入='7',预期='70')})
    t.script(4, "print({'F001':str(7*10)})")
    t.act('run')
    t.check(4)
    t.put(5, 入口文件=s.CODE+'app.py')
    code = t.p/s.CODE
    (code/COMMON).write_text("def convert(x):return str(int(x)*10) if x.isdigit() else 'error'")
    (code/'app.py').write_text("from common import convert as units\nunits.__name__='units'")
    t.script(5, DRIVER)


class Trial(unittest.TestCase):
    def setUp(self):
        self.t = t = base.RealRun()
        t.setUp()
        self.addCleanup(t.doCleanups)
        prepare(t)
        self.events = []
        self.binding = dict(project='Units',target='t',method='m',installation='i')
        self.actors = dict(dispatch='D',operator='O',reviewer='R')
        self.batch = dispatch.Batch(rae,self.binding,read=lambda:list(self.events),
                                    append=lambda head,rows:self.events.extend(rows))
        self.batch.snapshot = lambda:s.snapshot(t.p)
        self.plan = dict(feature='F001',case='正常',input='2',expected='20',
                         dependencies=[s.CODE+'app.py',s.CODE+COMMON],id='L1')

    def run_one(self):
        return feature_trial.execute(self.batch.snapshot(),'F001',self.binding)

    def test_prelock_and_whole(self):
        t = self.t
        trial = self.run_one()
        head = s.digest([])
        args = head,self.actors,[self.plan]
        with self.assertRaises(ValueError):
            self.batch.prepare(*args)
        self.assertFalse(self.events)
        pin = s.digest(trial)
        with self.assertRaises(ValueError):
            self.batch.prepare(*args,trial=trial,current_trial=lambda:None)
        for arm in trial['runs']:
            changed = copy.deepcopy(trial)
            changed['runs'][arm]['output'] = {}
            with self.assertRaises(ValueError):
                self.batch.prepare(*args,trial=changed,current_trial=lambda:s.digest(changed))
        pins = iter([pin, pin, None])
        with self.assertRaisesRegex(ValueError, '预检已撤回'):
            self.batch.prepare(*args,trial=trial,current_trial=lambda:next(pins))
        self.assertFalse(self.events)
        locks = self.batch.prepare(*args,trial=trial,current_trial=lambda:pin)
        self.assertEqual(locks[0]['trial_digest'],pin)
        self.assertEqual(t.act('status')[0]['有效阶段'],4)
        self.assertNotIn(v.history(5),self.batch.snapshot())
        with patch.dict(os.environ,RAE_FEATURE='F001'):
            self.assertFalse(t.act('run')[1])
            (t.p/s.CODE/'second.py').write_text((t.p/s.CODE/'app.py').read_text())
            self.assertTrue(t.act('run','补齐第二项')[1])
        self.assertEqual(t.act('status')[0]['有效阶段'],5)
        self.assertEqual(feature_trial.basis(self.batch.snapshot(),'F001'),locks[0]['trial_basis'])

    def test_target_only(self):
        for body in (DRIVER.replace('__import__(name).units','__import__("common").convert').replace(
                'except ModuleNotFoundError', "    units.__name__='units'\n    except ModuleNotFoundError"),
                DRIVER.replace("return {'不可用':'目标实现缺失'}",'raise'),
                DRIVER.replace('print({k:run(k) for k in keys})','print({})'),
                DRIVER.replace('RAE_SKIP_RECOVERY','UNUSED')):
            self.t.script(5,body)
            error = '仅撤目标实现' if '__import__("common")' in body else '.'
            with self.assertRaisesRegex(ValueError,error):
                self.run_one()

    def test_stale_or_sibling(self):
        trial = self.run_one()
        plan = dict(self.plan,dependencies=self.plan['dependencies'][:1])
        for wrong in (plan,dict(self.plan,feature='F002')):
            with self.assertRaises(ValueError):
                self.batch.prepare(s.digest([]),self.actors,[wrong],trial=trial,current_trial=lambda:s.digest(trial))
        (self.t.p/s.CODE/COMMON).write_text('pass')
        with self.assertRaises(ValueError):
            self.batch.prepare(s.digest([]),self.actors,[self.plan],trial=trial,current_trial=lambda:s.digest(trial))
        self.assertFalse(self.events)
