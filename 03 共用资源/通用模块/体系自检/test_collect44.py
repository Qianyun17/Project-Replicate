import copy
import json
import os
import unittest
from pathlib import Path
import test_verified as base
import dispatch
import rae

sha = dispatch.audit.sha
digest = rae.s.digest
actors = dict(dispatch='D', operator='O', reviewer='R')


class Receive(unittest.TestCase):
    def setUp(self):
        f = base.RealRun()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.finish()
        self.events = []
        binding = dict(project='Units', target='t', method='m', installation='i')
        self.batch = dispatch.Batch(rae, binding, read=lambda:list(self.events),
                                    append=lambda h,e:self.events.extend(e))
        self.batch.snapshot = lambda:rae.s.snapshot(f.p)
        plans = [dict(id=i, feature='F001', case=c, input='2', expected='20',
                      dependencies=['04 程序源码/app.py'])
                 for i,c in zip(['Z','B','A'], ['正常','保存重开','异常恢复'])]
        locks = self.batch.prepare(digest([]), actors, plans)
        self.head = digest(locks)
        self.directory = Path.cwd()/'.local'/'checks'
        decisions = dict(Z='实测', B='实测', A='不适用')
        manifests = {}
        self.record = dict(binding=binding, actors=dict(actors), head=self.head,
                           directory=str(self.directory), decisions=decisions, manifests=manifests)
        for role in ('original','execution','review'):
            (self.directory/role).mkdir(parents=True)
            manifests[role] = dict(actor='O' if role=='execution' else 'R', files={})
        for lock in locks:
            eid = lock['id']
            obs = {}
            for role,m in manifests.items():
                if eid=='A' and role=='execution':
                    continue
                data = dict(binding=digest(lock),role=role,actor=m['actor'])
                if role=='review':
                    data.update(reason='复核',observations=obs,decision=decisions[eid])
                else:
                    data.update(started=lock['time']+1,ended=lock['time']+2,
                                input='2',observed='20',trace='fixture',scope_basis='无触发')
                raw = (json.dumps(data,ensure_ascii=False)+'\r\n').encode()
                self.file(role,eid).write_bytes(raw)
                m['files'][eid] = obs[role] = sha(raw)
        for role,m in manifests.items():
            order = list(m['files']) if role=='execution' else sorted(m['files'])
            m['concat'] = dict(order=order,sha256=sha(b''.join(self.file(role,k).read_bytes() for k in order)))
        (self.directory/'execution'/'Z').mkdir()

    def file(self,role,eid):
        return self.directory/role/(eid+'.json')

    def collect(self, record=None, read=None):
        return self.batch.collect_verified(self.head, actors, trusted_read=read or (lambda:record or self.record))

    def test_mixed(self):
        self.assertEqual(len(self.collect()),3)
        self.assertEqual(len(self.events),6)
        self.assertRaises(ValueError,self.collect)
        rows = dispatch.audit.independent_progress(self.batch.snapshot(), self.events)
        self.assertEqual(len(rows['F001']['当前']),3)

    def test_manifest(self):
        for change in [
            lambda r:r['decisions'].pop('A'),
            lambda r:r['binding'].update(installation='other'),
            lambda r:r['actors'].update(reviewer='other'),
            lambda r:r['manifests']['original'].update(actor='O'),
            lambda r:r['manifests']['execution']['files'].update(A='bad'),
            lambda r:r['manifests']['review']['files'].pop('B'),
            lambda r:r['manifests']['execution']['concat']['order'].reverse(),
            lambda r:r['manifests']['review']['concat'].update(order=['A','B','B']),
            lambda r:r['manifests']['review'].pop('files'),
            lambda r:r.update(directory=str(self.directory.parent)),
        ]:
            r = copy.deepcopy(self.record)
            change(r)
            self.assertRaises(ValueError,self.collect,r)
            self.assertEqual(len(self.events),3)
        self.batch.withdraw(self.head,{'Z':'撤回'})
        self.head = self.record['head'] = digest(self.events)
        self.assertRaises(ValueError,self.collect)

    def test_files(self):
        p = self.file('execution','B')
        data = p.read_bytes()
        p.unlink()
        self.assertRaises(ValueError,self.collect)
        p.write_bytes(data + b' ')
        self.assertRaises(ValueError,self.collect)
        p.write_bytes(data)
        self.file('execution','A').write_bytes(data)
        self.assertRaises(ValueError,self.collect)

    def test_linked_receipt(self):
        p = self.file('execution', 'B')
        # Keep the exact expected bytes in the fixture's allowed input directory.
        target = p.rename(p.parent / 'Z' / p.name)
        try:
            p.symlink_to(target)
        except OSError as e:
            if os.name == 'nt' and getattr(e, 'winerror', None) == 1314:
                self.skipTest('native symlinks unavailable')
            raise
        with self.assertRaisesRegex(ValueError, '回件目录或原件类型异常'):
            self.collect()
        self.assertEqual(len(self.events), 3)

    def test_changed(self):
        def replace():
            p = self.file('execution','B')
            tmp = p.with_suffix('.tmp')
            tmp.write_bytes(p.read_bytes())
            tmp.replace(p)
        for mutate in (replace,lambda:self.record['actors'].update(operator='changed')):
            reads = []
            def source():
                if reads:
                    mutate()
                reads.append(True)
                return self.record
            self.assertRaises(ValueError,self.collect,read=source)
            self.assertGreaterEqual(len(reads),2)
            self.assertEqual(len(self.events),3)

    def test_missing_from_card_and_list(self):
        hidden = copy.deepcopy(self.events[0])
        hidden.update(id='gone',feature='F002')
        self.events.append(hidden)
        self.head = self.record['head'] = digest(self.events)
        self.assertRaises(ValueError,self.collect)
        self.assertEqual(len(self.events),4)

    def test_last_callback_and_lost_ack(self):
        reads = []
        def withdraw():
            if reads:
                (self.batch.p/'new-file').write_bytes(b'changed')
            reads.append(True)
            return self.record
        self.assertRaises(ValueError,self.collect,read=withdraw)
        self.assertEqual(len(self.events),3)
        (self.batch.p/'new-file').unlink()
        def lost(h,rows):
            self.events.extend(rows)
            raise OSError('lost acknowledgement')
        self.batch.append = lost
        self.assertRaises(OSError,self.collect)
        self.assertEqual(len(self.events),6)
        self.head = self.record['head'] = digest(self.events)
        self.assertRaises(ValueError,self.collect)
        self.assertEqual(len(self.events),6)

    def test_new_order_old_files(self):
        self.batch.withdraw(self.head,{'Z':'撤回'})
        new = dict(actors,dispatch='second')
        self.batch.prepare(digest(self.events),new,[dict(id='Z2', replaces='Z',feature='F001',
            case='正常',input='2',expected='20',dependencies=['04 程序源码/app.py'])])
        self.head = self.record['head'] = digest(self.events)
        self.assertRaises(ValueError,self.collect)
        self.assertEqual(len(self.events),5)
        for role in self.record['manifests'].values():
            del role['concat']
        self.record['decisions'].pop('Z')
        for role,m in self.record['manifests'].items():
            m['files'].pop('Z')
            self.file(role,'Z').unlink()
        (self.directory/'execution'/'Z').rmdir()
        self.assertEqual(len(self.collect()),2)
        current = dispatch.audit.independent_progress(self.batch.snapshot(),self.events)
        self.assertEqual(current['F001']['在办'],{'正常':'Z2'})

    def test_frozen_copy(self):
        (self.directory/'inputs.json').write_bytes(b'{}')
        self.assertRaises(ValueError,self.collect)
        target = self.directory.with_name('frozen')
        target.mkdir()
        for role,m in self.record['manifests'].items():
            (target/role).mkdir()
            for k,original in m['files'].items():
                data = self.file(role,k).read_bytes()
                self.assertEqual(sha(data),original)
                with (target/role/(k+'.json')).open('xb') as f:
                    f.write(data)
        self.record['directory'] = str(target)
        self.assertEqual(len(self.collect()),3)
