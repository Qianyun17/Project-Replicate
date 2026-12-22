"""Real journal and batch, synthetic host and call-site authority."""
import copy
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_verified as base
import controller
import dispatch
import rae

digest = rae.s.digest


class Host(unittest.TestCase):
    def setUp(self):
        f = base.RealRun()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.finish()
        with rae.single_writer():
            pass
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = Path(d.name).resolve()
        self.file = path / 'events.sqlite3'
        binding = dict(project='Units', installation='i', target='t', method='m')
        self.context = dict(binding=binding, directory=str(path), head=digest([]),
                            identity=[list(controller.identity(path, folder=True)[:2])],
                            not_before=1, expires=int(time.time())+600, withdrawn=False)
        self.actors = dict(dispatch='D',operator='O',reviewer='R')
        self.plan = dict(id='Z',feature='F001',case='正常',input='2',expected='20',
                         dependencies=['04 程序源码/app.py'])
        for mock in [patch.object(rae,'ROOT',Path.cwd()), patch.object(rae,'release',return_value='m'),
                     patch.object(dispatch,'context',side_effect=lambda *_:(rae.s.snapshot(f.p),binding))]:
            mock.start()
            self.addCleanup(mock.stop)
        self.commit(self.call('create',{}))

    def call(self, action, data):
        return controller.run(rae, action, trusted_read=lambda:dict(self.context,action=action,data=data))

    def commit(self, result):
        self.context.update(head=result['head'],identity=result['identity'])
        return result

    def prepare(self):
        return self.call('prepare',dict(actors=self.actors,plans=[self.plan]))

    def test_batch(self):
        lock = self.prepare()
        self.assertRaises(ValueError,self.prepare)
        self.commit(lock)
        blind = dict(actors=self.actors,ordered_ids=lock['ordered_ids'],trials=lock['trials'],
                     state=dict(operator='未发送',reviewer='未发送'),blind_checked=True)
        self.assertEqual(self.call('packet',blind)['packet']['rows'][0]['id'],'Z')
        blind['state']['operator']='未知'
        self.assertRaises(ValueError,self.call,'packet',blind)
        self.plan.update(id='Y',case='保存重开')
        self.assertRaises(ValueError,self.prepare)
        self.actors.update(dispatch='D2')
        self.assertEqual(self.prepare()['ordered_ids'],['Y'])

    def test_invalid(self):
        before = self.file.read_bytes()
        for invalid in [dict(withdrawn=True),dict(expires=1),dict(identity=[[0,1],[0,2]]),
                        dict(head='a'*64),dict(untrusted=True)]:
            with patch.dict(self.context,invalid):
                self.assertRaises(ValueError,self.prepare)
        self.plan.update(id='NUL')
        self.assertRaises(ValueError,self.prepare)
        self.assertEqual(before,self.file.read_bytes())

    def test_revoked(self):
        before = self.file.read_bytes()
        original = dispatch.Batch.apply
        def change(batch,*args,**kwargs):
            self.context['withdrawn']=True
            return original(batch,*args,**kwargs)
        with patch.object(dispatch.Batch,'apply',change):
            self.assertRaises(ValueError,self.prepare)
        self.assertEqual(before,self.file.read_bytes())

    def test_lost(self):
        old = copy.deepcopy(self.context)
        original = dispatch.Journal.append
        def lose(journal,*args):
            original(journal,*args)
            self.context['withdrawn']=True
        with patch.object(dispatch.Journal,'append',lose):
            self.assertRaises(ValueError,self.prepare)
        self.context=old
        self.assertRaises(ValueError,self.prepare)
        with controller.closing(dispatch.Journal(self.file.parent,old['binding'])) as journal:
            self.assertEqual(len(journal.read()),1)
