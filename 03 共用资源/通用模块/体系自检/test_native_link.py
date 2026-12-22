import unittest
from unittest.mock import patch
from pathlib import Path
from hashlib import sha256
import test_verified
import native_link as link


class Scoped(unittest.TestCase):
    def setUp(self):
        r = test_verified.RealRun()
        self.addCleanup(r.doCleanups)
        r.setUp()
        Path(link.stage.BOARD_HOLDS).parent.mkdir(exist_ok=True)
        Path(link.stage.BOARD_HOLDS).write_text('{}')
        f = link.stage.snapshot(r.p)
        root = str(Path.cwd())
        self.b = dict(root=root, project='Units', dedicated=True, installation='v1',
                      snapshot=link.stage.digest(f), target=link.stage.digest(link.verified.target(f)),
                      parent='p', child='c', parent_turn='pt', dispatch='sent', child_turn='ct',
                      installed_after=10, final_sha256=sha256(b'test').hexdigest())
        self.threads = {k:dict(id=k,createdAt=12,updatedAt=13,cwd=root,turns=[
            dict(id=k+'t',status='completed',itemsView='full',startedAt=13,items=[])]) for k in ('p','c')}
        self.threads['c']['parentThreadId']='p'
        self.threads['p']['createdAt']=5
        self.threads['p']['turns'][0]['items'] = [
            dict(type='subAgentActivity',agentThreadId='c',id=i,kind=j) for i,j in
            [('sent','started'),('subagent-completed-ct','completed')]]
        self.threads['c']['turns'][0]['items'] = [dict(type='agentMessage',text='test',phase='final_answer')]
        self.calls = []

    def rpc(self, method, args):
        self.calls.append(method)
        if method == 'thread/list':
            self.assertTrue(args['currentAccountOnly'] and args['useStateDbOnly'])
            self.assertEqual(args['cwd'], str(Path.cwd()))
            ids = args.get('includedThreadIds',['p'])
            return dict(data=[self.threads[k] for k in ids if (k=='c')==args['archived']],nextCursor=None)
        self.assertEqual(method,'thread/read')
        return dict(thread=self.threads[args['threadId']])

    def lookup(self):
        with patch.object(link.receipt,'installation_id',return_value='v1'):
            return link.locate(self.rpc,'Units',trusted_binding=lambda:self.b)

    def test_match(self):
        self.assertEqual(self.lookup()['回合'],'ct')
        self.assertEqual(self.calls.count('thread/read'),4)
        self.b['installation']='previous'
        self.calls.clear()
        with self.assertRaises(ValueError):self.lookup()
        self.assertFalse(self.calls)

    def test_reject(self):
        for k in ('dispatch','parent_turn','child_turn','snapshot','final_sha256'):
            with patch.dict(self.b,{k:'unrelated'}), self.assertRaises(ValueError):
                self.lookup()
        child=self.threads['c']
        for d,k,x in [(child,'cwd','other'),(child,'parentThreadId','other'),
                      (child['turns'][0],'itemsView','summary'),(child['turns'][0],'status','inProgress'),
                      (self.threads['p']['turns'][0]['items'][0],'kind','interacted')]:
            with patch.dict(d,{k:x}),self.assertRaises(ValueError):self.lookup()
        with self.assertRaises(ValueError):
            link.index(lambda *_:dict(data=[],nextCursor='repeat'),str(Path.cwd()))

    def test_hidden_child_and_changed_turn(self):
        rpc = self.rpc
        calls = []
        def hidden(method, args):
            if method == 'thread/list':
                self.assertNotIn('c',args.get('includedThreadIds',[]))
            if method == 'thread/read':
                calls.append(args['threadId'])
            return rpc(method,args)
        self.rpc = hidden
        self.lookup()
        self.assertEqual(calls,['p','c','p','c'])
        calls.clear()
        with patch.dict(self.b,dispatch='wrong'), self.assertRaises(ValueError):
            self.lookup()
        self.assertEqual(calls,['p'])
        with patch.dict(self.threads['c'],createdAt=9), self.assertRaises(ValueError):
            self.lookup()
        def changed(method,args):
            if calls.count('c') == 1:
                self.threads['c']['turns'][0]['completedAt'] = 40
            return hidden(method,args)
        self.rpc = changed
        calls.clear()
        with self.assertRaises(ValueError):
            self.lookup()

    def test_parent_fork(self):
        child = self.threads['c']
        child['forkedFromId'] = 'p'
        turn = child['turns'][0]
        turn['startedAtMs'] = 13567
        self.lookup()
        del turn['startedAt']
        self.lookup()
        with patch.dict(child,forkedFromId='other'),self.assertRaises(ValueError):
            self.lookup()
        with patch.dict(turn,startedAt=20),self.assertRaises(ValueError):
            self.lookup()


class ExampleScope(unittest.TestCase):
    setUp = Scoped.setUp
    lookup = Scoped.lookup
    rpc = Scoped.rpc

    def example(self):
        folder = link.project.folder('Example')
        target = folder / link.verified.TARGET
        target.parent.mkdir(parents=True)
        target.write_text('{"链接":"https://example.invalid/example"}', encoding='utf8')
        hashes = (link.stage.digest([link.verified.TARGET]),
                  link.stage.digest([sha256(target.read_bytes()).hexdigest()]))
        shipped = patch.dict(link.intake.SHIPPED, {'Example': hashes})
        shipped.start()
        self.addCleanup(shipped.stop)
        return target

    def test_static_example(self):
        target = self.example()
        self.assertEqual(self.lookup()['回合'], 'ct')
        self.assertEqual(self.calls.count('thread/read'), 4)
        self.calls.clear()
        target.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.lookup()
        target.unlink()
        with self.assertRaises(ValueError):
            self.lookup()
        self.assertFalse(self.calls)

    def test_unregistered_and_multiple(self):
        self.example()
        p = link.project.folder('Other')
        test_verified.rae.start(p, 'https://example.invalid/other', None)
        with self.assertRaisesRegex(ValueError, '未完成登记'):
            self.lookup()
        test_verified.rae.advance(p, 'next')
        with self.assertRaisesRegex(ValueError, '多个任务'):
            self.lookup()
        self.assertFalse(self.calls)

    def test_example_changes_during_read(self):
        target = self.example()
        rpc = self.rpc

        def changing(method, args):
            if method == 'thread/read':
                target.unlink()
            return rpc(method, args)

        self.rpc = changing
        with self.assertRaisesRegex(ValueError, '示例已变化'):
            self.lookup()
        self.assertEqual(self.calls.count('thread/read'), 1)
