import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_continuation28 as base
import dispatch
import issue_workflow
import native_link as link
import rae

s = rae.s


class Relay(unittest.TestCase):
    setUp = base.Transfer.setUp
    act = base.Transfer.act
    rpc = base.Transfer.rpc

    def setup_host(self):
        base.Transfer.prepare(self)
        self.binding.update(scope='/private/secret', step='secret')
        files = s.snapshot(self.p)
        ctx = dict(root=str(Path.cwd()), project='Units', method='fixture',
                   snapshot=s.digest(files), target=s.digest(rae.v.target(files)))
        self.rows = []
        self.host = dict(installation=self.binding['installation'], project='Units',
                         method='fixture', target=ctx['target'])
        self.batch = dispatch.Batch(rae, self.host, read=lambda:self.rows, append=None)
        self.batch.snapshot = lambda:s.snapshot(self.p)
        self.grant_data = dict(context=ctx, installation=self.host['installation'],
                               raw_target=dispatch.audit.sha(files[rae.v.TARGET]), no_trigger={})
        self.binding['orders'] = {}
        self.pin()

    def pin(self):
        self.head = s.digest(self.rows)
        self.grant = s.digest([self.grant_data, self.head])
        self.binding.update(head=self.head, grant=self.grant)

    def query(self):
        return link.reviewed_continuation(rae, self.rpc, trusted_read=lambda:self.binding,
                                          batch=self.batch, head=self.head, current_grant=lambda:self.grant)

    def test_empty_and_issue_only(self):
        self.setup_host()
        before = s.snapshot(self.p)
        result = self.query()
        self.assertEqual(result['独核记录状态'], '未登记')
        self.assertNotIn('secret', str(result))
        self.assertNotIn(str(Path.cwd()), str(result))
        self.assertEqual(self.calls, ['thread/list','thread/read','thread/read','thread/list'])
        self.calls.clear()
        issue_workflow.record(Path.cwd(), 'Units', '变动', '核实本机问题变化', [])
        self.assertEqual(before, s.snapshot(self.p))
        with self.assertRaises(ValueError):
            self.query()
        self.assertFalse(self.calls)

    def test_no_calls(self):
        self.setup_host()
        for change in [dict(grant=None), dict(head='wrong'), dict(withdrawn=True),
                       dict(project='other'), dict(expires=1), dict(orders={'extra':{}})]:
            with patch.dict(self.binding, change), self.assertRaises(ValueError):
                self.query()
        self.assertFalse(self.calls)

    def test_loss_during_read(self):
        self.setup_host()
        def lose(method, args):
            self.grant = None
            return base.Transfer.rpc(self, method, args)
        self.rpc = lose
        with self.assertRaises(ValueError):
            self.query()
        self.assertEqual(self.calls, ['thread/list'])

    def test_multiple_orders(self):
        self.setup_host()
        for n in ('1','2'):
            actor = dict(dispatch='D'+n, operator='O'+n, reviewer='R'+n)
            self.binding['orders'][n] = actor
            self.rows.append(dict(kind='lock', id=n, time=int(n), reviewer='R'+n, feature='F001',
                                  case='正常', lock=dict(project=self.grant_data['raw_target']),
                                  authority={**self.host, **actor}))
        self.pin()
        self.assertEqual(self.query()['派单数'], 2)
        self.calls.clear()
        orders = self.binding['orders']
        for wrong in [{'1':orders['1']}, {'1':orders['2'],'2':orders['1']},
                      {**orders, '1':dict(orders['1'], reviewer='O1')}]:
            with patch.dict(self.binding, orders=wrong), self.assertRaises(ValueError):
                self.query()
        self.assertFalse(self.calls)

    def test_redaction(self):
        row = dict(状态='保管链待核 /private/secret', 在办={}, 待复核={}, 当前={})
        report = dict(独核记录状态='保管链待核', 程序判定='执行中', 有效阶段=1,
                      独核累计=dict(已核=0), 逐项独审={'F001':row})
        self.assertEqual(link._summary(report)['分项']['F001']['状态'], '保管链待核')
        report['逐项独审']['secret'] = row
        with self.assertRaises(ValueError):
            link._summary(report)

    def test_head_changes_and_rpc_errors(self):
        self.setup_host()
        def changed(method, args):
            self.rows.append(dict(kind='withdraw', lock_id='missing'))
            return base.Transfer.rpc(self, method, args)
        self.rpc = changed
        with self.assertRaises(ValueError):
            self.query()
        self.assertEqual(self.calls, ['thread/list'])
        self.rows.clear()
        self.rpc = unittest.mock.Mock(side_effect=OSError('/private/secret'))
        with self.assertRaises(ValueError) as caught:
            self.query()
        self.assertNotIn('secret', str(caught.exception))
