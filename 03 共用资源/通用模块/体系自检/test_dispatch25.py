import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import test_verified as base
import dispatch
import rae


class Dispatch(unittest.TestCase):
    def test_external_head(self):
        with tempfile.TemporaryDirectory() as tmp, patch('pathlib.Path.cwd',return_value=Path(tmp).resolve()/'root'):
            d = Path(tmp).resolve()
            with closing(dispatch.Journal(d, {'project':'A'}, create=True)) as first:
                with closing(dispatch.Journal(d, {'project':'A'})) as second:
                    head = rae.s.digest([])
                    first.append(head,[{'id':'test'}])
                    self.assertRaises(ValueError,second.append,head,[{'id':'dupe'}])
                    self.assertEqual(second.read(),[{'id':'test'}])
                with closing(dispatch.Journal(d, {'project':'B'})) as wrong:
                    self.assertRaises(ValueError,wrong.read)
                self.assertRaises(FileExistsError,dispatch.Journal,d,{},create=True)

    def test_no_project_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            with patch('pathlib.Path.cwd',return_value=path):
                self.assertRaises(ValueError,dispatch.Journal,path,{},create=True)
                self.assertFalse(list(path.iterdir()))

    def test_interrupted(self):
        fixture = base.RealRun()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.finish()
        events = []
        binding = dict(project='Units',target='t',method='m',installation='i')
        actors = dict(dispatch='dispatch',operator='O',reviewer='R')
        plan = dict(id='X1',feature='F001',case='正常',input='2',expected='20',
                    dependencies=['04 程序源码/app.py'])
        def append(head, additions):
            self.assertEqual(head,rae.s.digest(events))
            events.extend(additions)
            raise OSError('lost response')
        batch = dispatch.Batch(rae,binding,read=lambda:list(events),append=append)
        batch.snapshot=lambda:rae.s.snapshot(fixture.p)
        first = rae.s.digest(events)
        self.assertRaises(ValueError,batch.prepare,first,{**actors,'operator':'R'},[plan])
        self.assertRaises(OSError,batch.prepare,first,actors,[plan])
        self.assertRaises(ValueError,batch.prepare,first,actors,[plan])
        self.assertRaises(ValueError,batch.prepare,rae.s.digest(events),actors,[{**plan,'id':'X2'}])
        self.assertEqual(len(events),1)
        self.assertRaises(OSError,batch.withdraw,rae.s.digest(events),{'X1':'撤回'})
        self.assertEqual(len(events),2)
        self.assertRaises(ValueError,batch.collect,rae.s.digest(events),actors,
                          [dict(id='X1',decision='实测',hashes={},bytes={})])
