import time
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import test_handoff24
import native_link as link
import rae


class Transfer(unittest.TestCase):
    setUp = test_handoff24.Handoff.setUp
    act = test_handoff24.Handoff.act

    def prepare(self):
        stamp = test_handoff24.Handoff.prepare(self)
        root = str(Path.cwd())
        rows = [dict(id=k, cwd=root, projectId=None, status=dict(type="notLoaded"), createdAt=t, updatedAt=40)
                for k,t in [('a', 2), ('b', 30)]]
        self.page = dict(data=rows, nextCursor=None)
        text = '已交回\nRAE-RESUME-1 ' + stamp
        self.final = dict(type='agentMessage', phase='final_answer', text=text)
        self.turn = dict(id='t', itemsView='full', status='completed', startedAt=10,
                         completedAt=29, items=[self.final])
        self.thread = dict(**rows[0], turns=[self.turn])
        self.binding = dict(root=root, dedicated=True, project_id='desktop', native_project_id=None,
                            installation=link.receipt.installation_id(), project='Units',
                            snapshot=stamp, order='first', parent='a', current='b', turn='t',
                            scope='仅技术验证', step='核探针', installed_after=8, withdrawn=False,
                            work='已交回', expires=int(time.time())+300,
                            final_sha256=sha256(text.encode()).hexdigest())
        self.calls = []
        patcher = patch.object(rae,'ROOT',Path.cwd())
        patcher.start()
        self.addCleanup(patcher.stop)
        Path('.local/rae-writer').touch(exist_ok=True)

    def rpc(self, method, args):
        self.calls.append(method)
        if method == 'thread/list':
            self.assertTrue(args['currentAccountOnly'] and args['useStateDbOnly'])
            self.assertEqual(args['cwd'],str(Path.cwd()))
            return self.page
        self.assertEqual((method,args),('thread/read',dict(threadId='a',includeTurns=True)))
        return dict(thread=self.thread)

    def verify(self):
        return link.continuation(rae,self.rpc,trusted_read=lambda:self.binding)

    def test_live(self):
        self.prepare()
        self.assertEqual(self.verify()['本步'],'核探针')
        self.assertEqual(self.calls,['thread/list','thread/read','thread/read','thread/list'])
        for state in ('在办','待核'):
            with patch.dict(self.binding,work=state):
                self.assertIn('禁止重派',self.verify()['本步'])

    def test_scope(self):
        self.prepare()
        for key, value in [('withdrawn', True), ('installation','old'), ('project','Else'),
                           ('dedicated',False), ('snapshot','bad'), ('expires',100)]:
            with patch.dict(self.binding,{key:value}),self.assertRaises(ValueError):
                self.verify()
        self.assertFalse(self.calls)
        for rows in ([],self.page['data'][:1],self.page['data'] + [dict(id='other')]):
            with patch.dict(self.page,data=rows),self.assertRaises(ValueError):
                self.verify()
        with patch.dict(self.page,nextCursor='more'),self.assertRaises(ValueError):
            self.verify()
        self.assertNotIn('thread/read',self.calls)

    def test_terminal(self):
        self.prepare()
        for row, updates in [(self.turn,dict(completedAt=None)),(self.turn,dict(completedAt=31)),
                             (self.turn,dict(status='interrupted')), (self.turn,dict(id='later')),
                             (self.thread,dict(forkedFromId='else')), (self.final,dict(truncated=True)),
                             (self.binding,dict(final_sha256='bad')), (self.thread,dict(cwd='else')),
                             (self.thread,dict(status=dict(type='active')))]:
            with patch.dict(row,updates),self.assertRaises(ValueError):
                self.verify()
        for text in ['已交回',self.final['text']+'\n其余',self.final['text']*2]:
            with patch.dict(self.final,text=text),patch.dict(self.binding,final_sha256=sha256(text.encode()).hexdigest()), self.assertRaises(ValueError):
                self.verify()

    def test_change(self):
        self.prepare()
        rpc=self.rpc
        def altered(method,args):
            if self.calls.count('thread/read')==1:
                self.turn['completedAt']=28
            return rpc(method,args)
        self.rpc=altered
        with self.assertRaises(ValueError):
            self.verify()

    def test_known_windows(self):
        self.prepare()
        prior = dict(self.page['data'][0], id='older')
        self.page['data'].append(prior)
        meta = dict(createdAt=2, updatedAt=40, busy=False, status='completed')
        self.binding['settled'] = {'older': meta}
        self.verify()
        for row, change in [(meta,dict(busy=True)), (meta,dict(updatedAt=41)),
                            (prior,dict(status=dict(type='active'))), (meta,dict(status='interrupted'))]:
            with patch.dict(row,change), self.assertRaises(ValueError):
                self.verify()
        self.page['data'].pop()
        with self.assertRaises(ValueError):
            self.verify()

    def test_setup(self):
        self.prepare()
        self.binding['installed_after'] = 17
        with self.assertRaises(ValueError):
            self.verify()
        event = dict(type='commandExecution',id='setup',status='completed',exitCode=0,
                     cwd=str(Path.cwd()),command='python3 -B rae.py setup')
        setup = dict(id='setup', verified_output=True, installation=self.binding['installation'],
                     receipt=sha256(rae.INSTALL.read_bytes()).hexdigest(),
                     command_sha256=sha256(event['command'].encode()).hexdigest())
        self.binding['setup'] = setup
        self.turn['items'].insert(0,event)
        self.verify()
        for row, change in [(event,dict(exitCode=1)), (event,dict(command='echo setup')),
                            (setup,dict(verified_output=False)), (setup,dict(receipt='changed')), (setup,dict(installation='old')),
                            (self.thread,dict(turns=[{},self.turn])),
                            (self.turn,dict(items=[self.final,event]))]:
            with patch.dict(row,change), self.assertRaises(ValueError):
                self.verify()
