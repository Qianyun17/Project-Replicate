import unittest

import test_relay49
import native_link
from rae import v


class Assignment(unittest.TestCase):
    def test_replacement_and_roles(self):
        orders = {}
        events = []
        for key, case, op, reviewer in [('old','正常','Alice','Bob'), ('keep','保存重开','Bob','Alice'),
                                        ('new','正常','Bob','Carol')]:
            owner = dict(operator=op, reviewer=reviewer, dispatch='private-' + key)
            orders[key] = owner
            events.append(dict(kind='lock', id=key, feature='F001', case=case, time=1,
                               authority=owner, reviewer=reviewer))
        events.extend(dict(kind='withdraw', id='end-'+key, time=2, lock_id=key) for key in ('old','keep'))
        self.assertEqual(native_link._orders(events, dict(reversed(list(orders.items())))), 3)
        files = {v.card(2): '{"功能":{"F001":{}}}'}
        report = dict(逐项独审=v.independent_progress(files, events), 独核记录状态='本轮已读取')
        result = native_link._assignments(events, report)
        self.assertEqual(result, {'F001': {'正常':dict(状态='在办',委托=3,执行=2,独审=3),
                                          '保存重开':dict(状态='待复核',委托=2,执行=2,独审=1)}})
        events[2]['feature'] = 'F002'
        with self.assertRaises(ValueError):
            native_link._assignments(events, report)
        report['独核记录状态'] = '保管链待核'
        self.assertIsNone(native_link._assignments(events, report))
