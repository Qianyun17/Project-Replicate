import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

import rae
import native_link
import test_continuation28 as transfer


class Delivered(unittest.TestCase):
    setUp = transfer.Transfer.setUp
    act = transfer.Transfer.act
    rpc = transfer.Transfer.rpc

    def git(self, *args):
        return subprocess.check_output(['git', *args]).decode().strip()

    def install(self):
        transfer.Transfer.prepare(self)
        self.git('init', '-q')
        self.q = rae.project.folder('Received')
        rae.start(self.q, 'https://example.invalid/delivered', None)
        (self.q/rae.v.card(1)).write_text('{}')
        self.file = self.q / 'text'
        self.file.write_bytes(b'one')
        (self.q / '.gitignore').write_bytes(b'ignored\n')
        for p in sorted(self.q.rglob('*'),reverse=True):
            if p.is_dir() and not any(p.iterdir()):
                p.rmdir()
        self.commit()

    def commit(self):
        self.git('add', '-f', '--', str(self.q))
        self.git('-c', 'user.email=test@example.invalid', '-c', 'user.name=Test', 'commit', '-qm', 'baseline')
        self.proof = dict(root=str(Path.cwd()), installation=native_link.receipt.installation_id(),
                          method='fixture', expires=int(time.time())+120, head=self.git('rev-parse','HEAD'),
                          trees={self.q.name:self.git('rev-parse','HEAD:'+self.q.as_posix())})

    def verify(self, reader=None):
        return native_link.continuation(rae,self.rpc,trusted_read=lambda:self.binding,
                                        read_release=reader or (lambda:self.proof))

    def test_entry(self):
        self.install()
        with self.assertRaisesRegex(ValueError, '已交付'):
            rae.resume_project(None)
        self.assertEqual(rae.resume_project('Units'),self.p)
        self.verify()
        self.assertEqual(self.calls.count('thread/read'),2)
        output=io.StringIO()
        with patch.object(sys,'argv',['rae.py','resume']),contextlib.redirect_stdout(output):
            try:
                rae.main(read_release=lambda:self.proof)
            except SystemExit as e:
                self.assertIn(e.code,(0,1))
        self.assertEqual(json.loads(output.getvalue())['续作项目'],'Units')
        with patch.dict(self.binding,dedicated=False), self.assertRaises(ValueError):
            self.verify()
        self.assertRaises(ValueError,transfer.Transfer.verify,self)

    def test_provenance(self):
        self.install()
        for k,v in [('root','other'),('head','0'*40),('trees',{}),('method','unknown'),
                    ('installation','old'),('expires',1),('trees',{'Received':'0'*40})]:
            with patch.dict(self.proof,{k:v}),self.assertRaises(ValueError):
                self.verify()
        self.assertFalse(self.calls)
        self.assertRaises(ValueError,self.verify,lambda:None)
        it=iter([self.proof,dict(self.proof,expires=self.proof['expires']+1)])
        self.assertRaises(ValueError,self.verify,lambda:next(it))
        (self.q/rae.v.TARGET).unlink()
        self.assertRaises(ValueError,self.verify)

    def test_physical(self):
        self.install()
        ignored=self.q/'ignored'
        ignored.write_bytes(b'new')
        self.assertRaises(ValueError,self.verify)
        ignored.unlink()
        self.file.write_bytes(b'two')
        self.assertRaises(ValueError,self.verify)
        self.git('add',str(self.file))
        self.file.write_bytes(b'one')
        self.assertRaises(ValueError,self.verify)
        self.git('restore','--staged',str(self.file))
        self.verify()
        def changed(*args):
            self.file.write_bytes(b'new')
            return transfer.Transfer.rpc(self,*args)
        self.rpc=changed
        self.assertRaises(ValueError,self.verify)

    def test_unfinished(self):
        self.install()
        other=rae.project.folder('Partial')
        rae.start(other,'https://example.invalid/other',None)
        with self.assertRaisesRegex(ValueError,'未完成登记'):
            self.verify()
        rae.advance(other,'next')
        self.assertRaises(ValueError,self.verify)
        self.assertFalse(self.calls)

    def test_same_link_and_board(self):
        self.install()
        path=self.q/rae.v.TARGET
        doc=json.loads(path.read_bytes())
        doc['链接']='https://example.invalid/units'
        path.write_text(json.dumps(doc),encoding='utf8')
        self.commit()
        self.assertRaises(ValueError,self.verify)
        rae.advance(self.q,'next')
        self.assertRaises(ValueError,self.verify)
        self.assertFalse(self.calls)

    def test_missing_target(self):
        self.install()
        (self.q/rae.v.TARGET).unlink()
        with self.assertRaisesRegex(ValueError,'缺目标'):
            rae.resume_project(None)
        self.assertRaises(ValueError,self.verify)
        import shutil
        shutil.rmtree(self.q)
        self.assertRaises(ValueError,self.verify)
        (self.q/'assets').mkdir(parents=True)
        (self.q/'assets/1.json').write_text('{}')
        self.assertEqual(rae.resume_project(None),self.p)

    def test_native_and_stop(self):
        import test_native_link
        self.install()
        fixture=test_native_link.Scoped()
        fixture.threads={k:dict(id=k,createdAt=12,updatedAt=13,cwd=str(Path.cwd()),turns=[
            dict(id=k+'t',status='completed',itemsView='full',startedAt=13,items=[])]) for k in ('p','c')}
        fixture.calls=[]
        fixture.threads['c']['parentThreadId']='p'
        fixture.threads['p']['turns'][0]['items']=[
            dict(type='subAgentActivity',agentThreadId='c',id=i,kind=j)
            for i,j in [('sent','started'),('subagent-completed-ct','completed')]]
        fixture.threads['c']['turns'][0]['items']=[dict(type='agentMessage',text='test',phase='final_answer')]
        files=rae.s.snapshot(self.p)
        b=dict(root=str(Path.cwd()), project='Units', dedicated=True, installation=self.proof['installation'],
               snapshot=rae.s.digest(files),target=rae.s.digest(rae.v.target(files)),parent='p',child='c',
               parent_turn='pt',dispatch='sent',child_turn='ct',installed_after=10,
               final_sha256=native_link.sha256(b'test').hexdigest())
        def locate():
            return native_link.locate(fixture.rpc,'Units',trusted_binding=lambda:b,read_release=lambda:self.proof)
        self.assertEqual(locate()['回合'],'ct')
        fixture.calls.clear()
        Path(rae.s.BOARD_HOLDS).write_text(json.dumps({'Units':'暂停'}))
        self.assertRaises(ValueError,locate)
        Path(rae.s.BOARD_HOLDS).write_text('{}')
        (self.p/rae.s.HOLD).write_text('hold')
        self.assertRaises(ValueError,locate)
        (self.p/rae.s.HOLD).unlink()
        (self.p/rae.intake.NOTE).write_text('用户已取消本次复刻，请勿继续。',encoding='utf8')
        self.assertRaises(ValueError,locate)
        self.assertFalse(fixture.calls)

    def test_multiple_deliveries(self):
        self.install()
        first=self.proof['trees']
        self.q=rae.project.folder('Second')
        rae.start(self.q,'https://example.invalid/second',None)
        for p in sorted(self.q.rglob('*'),reverse=True):
            if p.is_dir() and not any(p.iterdir()):
                p.rmdir()
        self.commit()
        self.assertRaises(ValueError,self.verify)
        self.proof['trees'].update(first)
        self.verify()
        Path(rae.project.BOARD).write_bytes(b'')
        self.assertRaises(ValueError,self.verify)
