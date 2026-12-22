import copy
import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_collect44 as mixed
import test_partial40 as partial
import test_argv35 as edges
import dispatch
import rae

digest = rae.s.digest


def grant(batch, events, actors):
    return dict(binding=batch.binding.copy(), actors=dict(actors), head=digest(events),
                ordered_ids=[e['id'] for e in events if e['kind']=='lock'
                             and e['authority']['dispatch']==actors['dispatch']],
                trials={e['id']:e['trial_digest'] for e in events if 'trial_digest' in e},
                state={'operator':'未发送','reviewer':'未发送'},
                not_before=int(time.time())-60, expires=int(time.time())+600,
                withdrawn=False, blind_checked=True)


class Blind(unittest.TestCase):
    def setup_batch(self):
        f = mixed.Receive()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.g = grant(f.batch, f.events, mixed.actors)

    def send(self, callback=None):
        f = self.f
        return f.batch.blind_packet(digest(f.events), mixed.actors, trusted_read=callback or (lambda:self.g))

    def test_sequence_and_receipt(self):
        self.setup_batch()
        f = self.f
        files = f.batch.snapshot()
        before = digest(f.events)
        out = self.send()
        self.assertEqual(out,self.send())
        self.assertIn("decision 只填“实测”，有依据的不适用只填“不适用”",out["reviewer"])
        self.assertEqual(set(out),{'rows','operator','reviewer'})
        self.assertEqual(out['rows'],[dict(id=e['id'],binding=digest(e),case=e['case'],input='2')
                                      for e in f.events])
        self.assertEqual(digest(f.events),before)
        self.assertEqual(files,f.batch.snapshot())
        for word in ('expected','dependencies','20','app.py','Units'):
            self.assertNotIn(word,out['operator']+out['reviewer'])
        self.assertEqual(len(f.collect()),3)
        self.g = grant(f.batch,f.events,mixed.actors)
        self.assertRaises(ValueError,self.send)

    def test_grant(self):
        self.setup_batch()
        for change in (dict(state={'operator':'已发','reviewer':'未发送'}),
                       dict(state={'operator':'未发送','reviewer':'未知'}),
                       dict(blind_checked=1),dict(withdrawn=0),dict(withdrawn=True),
                       dict(not_before=0),dict(expires=1),dict(not_before=int(time.time())+300),
                       dict(ordered_ids=['A','B','Z']),dict(ordered_ids=['Z','B']),
                       dict(head='wrong'),dict(binding={}),dict(actors={}),dict(extra=True)):
            self.assertRaises(ValueError,self.send,lambda:{**self.g,**change})
        with patch('time.time',side_effect=[self.g['not_before'],self.g['expires']]):
            self.assertRaises(ValueError,self.send)
        calls=[]
        def changed():
            if calls:
                self.g['expires'] += 100
            calls.append(True)
            return self.g
        self.assertRaises(ValueError,self.send,changed)
        self.assertEqual(len(calls),2)

    def test_partial_receipt_and_withdrawal(self):
        self.setup_batch()
        f=self.f
        data=f.record
        files={k:f.file(k,'B').read_bytes() for k in data['manifests']}
        f.batch.collect(f.head,mixed.actors,[dict(id='B',decision='实测',bytes=files,
            hashes={k:dispatch.audit.sha(v) for k,v in files.items()})])
        self.g = grant(f.batch,f.events,mixed.actors)
        self.assertRaises(ValueError,self.send)
        self.g['ordered_ids'].remove('B')
        self.assertRaises(ValueError,self.send)
        f.batch.withdraw(digest(f.events),{'Z':'撤回'})
        self.g.update(head=digest(f.events),ordered_ids=['A'])
        self.assertRaises(ValueError,self.send)
        other=dict(mixed.actors,dispatch='D2')
        f.batch.prepare(digest(f.events),other,[dict(id='R2',case='正常',feature='F001',input='2',
            expected='private-answer',dependencies=['04 程序源码/app.py'],replaces='Z')])
        second=grant(f.batch,f.events,other)
        packet=f.batch.blind_packet(second['head'],other,trusted_read=lambda:second)
        self.assertEqual([r['id'] for r in packet['rows']],['R2'])
        self.assertNotIn('private-answer',json.dumps(packet))
        self.assertRaises(ValueError,f.batch.blind_packet,second['head'],mixed.actors,trusted_read=lambda:second)

    def test_inflight_change(self):
        self.setup_batch()
        f=self.f
        app=f.batch.p/'04 程序源码/app.py'
        calls=[]
        def changed():
            if calls:
                app.write_bytes(app.read_bytes()+b'\n')
            calls.append(True)
            return self.g
        self.assertRaises(ValueError,self.send,changed)
        self.assertEqual(len(calls),2)
        self.assertRaises(ValueError,self.send)
        self.assertEqual(len(dispatch.audit.independent_progress(f.batch.snapshot(),f.events)['F001']['在办']),3)

    def test_trial(self):
        f=partial.Trial()
        f.setUp()
        self.addCleanup(f.doCleanups)
        trial=f.run_one()
        f.batch.prepare(digest([]),f.actors,[f.plan],trial=trial,current_trial=lambda:digest(trial))
        g=grant(f.batch,f.events,f.actors)
        def send():
            return f.batch.blind_packet(g['head'],f.actors,trusted_read=lambda:g)
        out=send()
        (f.t.p/rae.s.CODE/'second.py').write_text('unrelated')
        self.assertEqual(out,send())
        g['trials'].clear()
        self.assertRaises(ValueError,send)
        g['trials']={'L1':digest(trial)}
        for rel in (rae.s.CODE+partial.COMMON,rae.v.SCRIPTS[5]):
            p=f.t.p/rel
            old=p.read_bytes()
            p.write_bytes(old+b'\n')
            self.assertRaises(ValueError,send)
            p.write_bytes(old)

    def test_group(self):
        self.setup_batch()
        f=self.f
        other=dict(mixed.actors,dispatch='group')
        matrix=f.batch.argv_cases('F001',edges.SPEC)
        plan=edges.edges.plan('F001','E1',['04 程序源码/app.py'],edges.SPEC,edges.rows(matrix,1))
        lock,=f.batch.prepare(digest(f.events),other,[plan])
        g=grant(f.batch,f.events,other)
        out=f.batch.blind_packet(g['head'],other,trusted_read=lambda:g)
        self.assertEqual(json.loads(out['rows'][0]['input']),matrix)
        self.assertNotIn('baseline',json.dumps(out))
        self.assertIn('组样行号：1',out['operator'])
        packet=edges.packet(lock,edges.rows(matrix,lock['time']+1),edges.rows(matrix,lock['time']+10000))
        directory=f.directory.with_name('group')
        manifests={}
        for role,data in packet['bytes'].items():
            (directory/role).mkdir(parents=True)
            (directory/role/'E1.json').write_bytes(data)
            manifests[role]=dict(actor=json.loads(data)['actor'],files={'E1':dispatch.audit.sha(data)})
        record=dict(binding=g['binding'],actors=other,head=g['head'],directory=str(directory),
                    decisions={'E1':'实测'},manifests=manifests)
        wrong = dict(record, decisions={'E1':'通过'})
        with self.assertRaises(ValueError):
            f.batch.collect_verified(g['head'], other, trusted_read=lambda:wrong)
        self.assertEqual(len(f.batch.collect_verified(g['head'],other,trusted_read=lambda:record)),1)

    def test_normal_input_like_group(self):
        self.setup_batch()
        f=self.f
        actors=dict(mixed.actors,dispatch='second')
        raw='[{"id":"A","argv":["a"]}]'
        plan=dict(feature='F001',id='P1',case='新样本',input=raw,expected='FORBIDDEN',
                  dependencies=['04 程序源码/app.py'])
        f.batch.prepare(digest(f.events),actors,[plan])
        g=grant(f.batch,f.events,actors)
        packet=f.batch.blind_packet(g['head'],actors,trusted_read=lambda:g)
        self.assertNotIn('组样行号',packet['operator'])
        self.assertNotIn('FORBIDDEN',json.dumps(packet))
        self.assertEqual(packet['rows'][0]['input'],raw)
        self.assertEqual(len(packet['rows']),1)


class IdentityGuidance(unittest.TestCase):
    def test_actor_handoff(self):
        import blind

        rows = [dict(id='A', binding='b', case='异常恢复', input='  sample  ')]
        for web in (False, True):
            packet = blind.packet(copy.deepcopy(rows), [], web=web)
            self.assertEqual(packet['rows'], rows)
            for role in ('operator', 'reviewer'):
                for text in ('本人原生编号', '只回问原派发方', '父窗', '选题', '类别和时点'):
                    self.assertIn(text, packet[role])
                self.assertNotIn('  sample  ', packet[role])
