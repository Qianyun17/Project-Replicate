"""Synthetic custody, real installation lock and project receipts."""
import unittest
from unittest.mock import patch

import test_collect44 as base
import dispatch
import rae
import verified_return


class Reentry(unittest.TestCase):
    setUp = base.Receive.setUp
    file = base.Receive.file
    collect = base.Receive.collect

    def test_inspect_inside_callback(self):
        initial = self.batch.snapshot()
        calls = []

        def read():
            calls.append(1)
            dispatch.inspect(rae, 'Units')
            return self.record

        with patch.object(rae, 'release', return_value='m'), \
                patch.object(dispatch, 'context', return_value=(initial, self.batch.binding)), \
                patch.object(dispatch, 'store', wraps=dispatch.store) as store:
            with self.assertRaisesRegex(ValueError, '写锁不可用'):
                self.collect(read=read)
            store.assert_not_called()
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.batch.snapshot(), initial)
        self.assertEqual(self.head, base.digest(self.events))

    def test_in_place_change_before_write(self):
        calls = []

        def change():
            if calls:
                self.record['actors']['operator'] = 'other'
            calls.append(1)
            return self.record

        with patch.object(dispatch, 'store', wraps=dispatch.store) as store:
            with self.assertRaisesRegex(ValueError, '授权或清单已变'):
                self.collect(read=change)
            store.assert_not_called()
        self.assertEqual(self.head, base.digest(self.events))

    def test_late_change(self):
        initial = self.batch.snapshot()
        for mode in ('grant', 'file'):
            calls = []

            def late():
                calls.append(1)
                if len(calls) == 3:
                    self.assertEqual(len(set(self.batch.snapshot()) - set(initial)), 8)
                    if mode == 'grant':
                        return None
                    p = self.file('original', 'Z')
                    p.write_bytes(p.read_bytes() + b' ')
                return self.record

            self.assertRaises(ValueError, self.collect, read=late)
            self.assertEqual(len(calls), 3)
            self.assertEqual(self.head, base.digest(self.events))

    def test_once_per_batch(self):
        read = unittest.mock.Mock(return_value=self.record)
        with patch.object(verified_return, 'read', wraps=verified_return.read) as frozen:
            self.assertEqual(len(self.collect(read=read)), 3)
            self.assertEqual(read.call_count, 3)
            self.assertEqual(frozen.call_count, 2)
        self.assertEqual(len(self.events), 6)
