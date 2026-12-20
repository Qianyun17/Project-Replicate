import copy
import json
import time
import unittest
from pathlib import Path

import test_verified as base
import argv_edges as edges
import dispatch
import rae


SPEC = dict(prefix=['-b'], batch=True, paths=True, limits=[16], combinations=[['--x', '']])
ACTORS = dict(dispatch='D', operator='O', reviewer='R')


def rows(matrix, start):
    return [dict(**case, pid=n + (12 if start < 100000 else 100 + start % 100000), started=start+2*n, ended=start+2*n+1,
                 stdout='00ff', stderr='fe' if n==0 else '', code=int(n==0))
            for n,case in enumerate(matrix)]


def packet(prior, original, execution):
    matrix = json.loads(prior['lock']['input'])
    raw, hashes = {}, {}
    for name in ('original','execution','review'):
        data = dict(role=name, binding=rae.s.digest(prior),
                    actor='O' if name=='execution' else 'R')
        if name=='review':
            data.update(reason='逐行核对', decision='实测', observations=hashes.copy())
        else:
            trace = original if name=='original' else execution
            data.update(started=trace[0]['started'], ended=trace[-1]['ended'],
                        input=prior['lock']['input'], observed=edges.observed(matrix, trace), trace=trace)
        raw[name] = json.dumps(data).encode()
        hashes[name] = dispatch.audit.sha(raw[name])
    return dict(id=prior['id'], decision='实测', bytes=raw, hashes=hashes)


class Edges(unittest.TestCase):
    def test_selection(self):
        matrix = edges.cases({'正常':{'输入':'[ "-b", "" ]'}}, **SPEC)
        lookup = {c['id']:c['argv'] for c in matrix}
        self.assertNotIn('empty',lookup)
        for i in range(3):
            self.assertEqual(lookup[f'empty-{i}'][1+i], '')
        for n in (15,16,17):
            self.assertEqual(len(lookup[f'component-{n}-wide'][-1].split('/')[-1].encode()),n)
            self.assertEqual(len(lookup[f'whole-{n}-ascii'][-1].encode()),n)
        for change in (dict(batch=1),dict(limits=[0]),dict(prefix=['a\0']),dict(combinations=[['a'],True])):
            self.assertRaises(ValueError,edges.cases,{},**{**SPEC,**change})

    def test_scope(self):
        for source in ([["a"], {"file":"data"}, ""], [["a"], {}, "x"]):
            self.assertRaises(ValueError, edges.cases, {"正常":{"输入":json.dumps(source)}}, **SPEC)
        matrix = edges.cases({}, **SPEC)
        original = rows(matrix, 10)
        other = rows(matrix, 11)
        other[0]['pid'] = original[0]['pid']
        for side in (original,other):
            for n,row in enumerate(side):
                row.update(started=row['started']+n,ended=row['ended']+n+1)
        self.assertRaises(ValueError,edges.compare,matrix,original,other)

    def test_compare(self):
        matrix = edges.cases({}, **SPEC)
        original = rows(matrix, 100)
        changed = rows(matrix, 500)
        changed[1].update(stdout='ff00',stderr='00',code=2)
        out = edges.compare(matrix, original, changed)
        self.assertEqual(out['differences'],[dict(id='short',fields=['stdout','stderr','code'])])
        self.assertEqual(out['original_errors'], ['empty'])
        for bad in (changed[:-1], changed[::-1], changed[:1]+changed[:-1], [],
                    [{**changed[0], 'code':True}]+changed[1:],
                    [{**changed[0], 'timeout':True}]+changed[1:]):
            self.assertRaises(ValueError,edges.compare,matrix,original,bad)

    def test_dispatch(self):
        f = base.RealRun()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.finish()
        events = []
        batch = dispatch.Batch(rae,dict(project='Units',target='t',method='m',installation='i'),
                               read=lambda:list(events),append=lambda h,e:events.extend(e))
        batch.snapshot = lambda: rae.s.snapshot(f.p)
        with rae.single_writer():
            pass
        matrix = batch.argv_cases('F001', SPEC)
        plan = edges.plan('F001','edge1',['04 程序源码/app.py'],SPEC,rows(matrix, 1))
        head = rae.s.digest([])
        for bad in (plan['argv_group']['baseline'][:-1], [{**x,'code':1} for x in rows(matrix,1)]):
            p = copy.deepcopy(plan)
            p['argv_group']['baseline'] = bad
            self.assertRaises(ValueError,batch.prepare,head,ACTORS,[p])
        lock, = batch.prepare(head,ACTORS,[plan])
        head = rae.s.digest(events)
        good = packet(lock,rows(matrix,lock['time']+1),rows(matrix,lock['time']+10000))
        for change in (dict(stderr=''),dict(stdout='ff'),dict(code=True),dict(ended=1)):
            broken = copy.deepcopy(good)
            raw = broken['bytes']
            data = json.loads(raw['execution'])
            data['trace'][0].update(change)
            raw['execution'] = json.dumps(data).encode()
            broken['hashes']['execution'] = dispatch.audit.sha(raw['execution'])
            self.assertRaisesRegex(ValueError,'边界|进程',batch.collect,head,ACTORS,[broken])
            self.assertEqual(events,[lock])
        accepted, = batch.collect(head,ACTORS,[good])
        def current():
            return dispatch.audit.independent_progress(batch.snapshot(),events)['F001']['当前']
        self.assertIn('新样本',current())
        self.assertRaises(ValueError,batch.collect,rae.s.digest(events),ACTORS,[good])
        path = f.p / accepted['execution']
        saved = path.read_bytes()
        path.unlink()
        self.assertNotIn('新样本',current())
        path.write_bytes(saved)
        self.assertIn('新样本',current())
        batch.withdraw(rae.s.digest(events),{'edge1':'撤回'})
        self.assertNotIn('新样本',current())
