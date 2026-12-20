from unittest import TestCase
from unittest.mock import patch

import test_continuation28 as base


class Archived(TestCase):
    setUp = base.Transfer.setUp
    act = base.Transfer.act
    verify = base.Transfer.verify

    def prepare(self):
        base.Transfer.prepare(self)
        self.parent = self.page['data'].pop(0)
        self.saved = dict(id='a', createdAt=2, updatedAt=40)
        self.binding['archived_parent'] = self.saved
        self.archive = dict(data=[self.parent], nextCursor=None)

    def rpc(self, method, args):
        if method == 'thread/list' and args['archived']:
            self.assertEqual(args['includedThreadIds'], ['a'])
            self.assertNotIn('cursor', args)
            self.assertTrue(args['currentAccountOnly'] and args['useStateDbOnly'])
            self.assertEqual(args['cwd'], self.binding['root'])
            self.calls.append('archived')
            return self.archive
        if args.get('cursor') == 'more':
            return dict(data=[self.older], nextCursor=None)
        return base.Transfer.rpc(self, method, args)

    def test_paged_live_then_exact_archive(self):
        self.prepare()
        self.older = dict(self.parent, id='older')
        self.page['nextCursor'] = 'more'
        self.binding['settled'] = {'older': dict(createdAt=2, updatedAt=40, busy=False, status='completed')}
        self.assertEqual(self.verify()['本步'], '核探针')
        self.assertEqual(self.calls, ['thread/list','archived','thread/read','thread/read','thread/list','archived'])
        for work in ('在办','待核'):
            with patch.dict(self.binding, work=work):
                self.assertIn('禁止重派', self.verify()['本步'])

    def test_no_fallback_or_conflicting_index(self):
        self.prepare()
        for meta in [None, {}, dict(self.saved, id='else'), dict(self.saved, createdAt=True)]:
            with patch.dict(self.binding, archived_parent=meta), self.assertRaises(ValueError):
                self.verify()
        with patch.dict(self.binding):
            del self.binding['archived_parent']
            with self.assertRaises(ValueError):
                self.verify()
        for row in [self.parent, dict(self.parent, id='unknown')]:
            with patch.dict(self.page, data=self.page['data']+[row]), self.assertRaises(ValueError):
                self.verify()
        self.assertNotIn('archived', self.calls)
        for value in [dict(data=[]), dict(data=[self.parent]*2), dict(nextCursor='next')]:
            with patch.dict(self.archive, value), self.assertRaises(ValueError):
                self.verify()
        for value in [dict(id='else'), dict(projectId='else'), dict(cwd='else'), dict(updatedAt=41),
                      dict(forkedFromId='other'), dict(status=dict(type='active'))]:
            with patch.dict(self.parent, value), self.assertRaises(ValueError):
                self.verify()
        self.assertNotIn('thread/read', self.calls)

    def test_changes_between_reads(self):
        self.prepare()
        original = self.rpc
        for obj, delta in [(self.page, dict(data=[self.parent]+self.page['data'])),
                           (self.thread, dict(updatedAt=41)), (self.thread, dict(createdAt=1)),
                           (self.turn, dict(status='interrupted')), (self.final, dict(text='changed')),
                           (self.binding, dict(expires=1)), (self.binding, dict(withdrawn=True)),
                           (self.parent, dict(updatedAt=41))]:
            with self.subTest(change=delta), patch.dict(obj):
                self.calls.clear()
                def changed(method, args):
                    if self.calls.count('thread/read') == 1:
                        obj.update(delta)
                    return original(method, args)
                with patch.object(self, 'rpc', changed), self.assertRaises(ValueError):
                    self.verify()
