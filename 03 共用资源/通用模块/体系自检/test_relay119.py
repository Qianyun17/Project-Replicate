import unittest
from unittest.mock import patch

import test_partial40 as fixture
import intake
from test_verified import rae, stage as s, v
from feature_trial import routes


class Relay(unittest.TestCase):
    def setUp(self):
        self.t = fixture.base.RealRun()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)


    def view(self, events=None):
        report, _ = rae.advance(self.t.p, 'status', custody=events)
        return report['逐项接续']['逐项']

    def test_partial_and_hold(self):
        fixture.prepare(self.t)
        view = self.view()
        self.assertEqual(view['F001']['本地'], '可独立预检')
        self.assertEqual(view['F002']['本地'], '待依赖')
        self.assertEqual(set(view['F001']['独核'].values()), {'待核'})
        (self.t.p / v.SCRIPTS[5]).unlink()
        self.assertEqual(self.view()['F001']['本地'], '待核')
        report, _ = self.t.act('status')
        f = s.snapshot(self.t.p)
        self.assertEqual(routes({**f, intake.NOTE:'用户暂停本次复刻。'}, report), {})

    def test_shared(self):
        put = self.t.put

        def with_shared_entry(n, **card):
            if n == 3:
                card['方案']['F001']['实现位置'] += '\n' + s.CODE + 'second.py'
            put(n, **card)

        with patch.object(self.t, 'put', with_shared_entry):
            fixture.prepare(self.t)
        (self.t.p / s.CODE / 'second.py').write_text('value=1')
        view = self.view()
        self.assertEqual(view['F001']['本地'], '可独立预检')
        self.assertEqual(view['F002']['本地'], '整批')

    def test_locks(self):
        fixture.prepare(self.t)
        first = dict(kind='lock', id='L', feature='F001', case='正常', reviewer='R', time=1)
        other = dict(first, id='M', case='保存重开')
        withdrawn = dict(kind='withdraw', id='W', lock_id='M', time=2)
        items = self.view([first, other, withdrawn])['F001']['独核']
        self.assertIn('在办', items['正常'])
        self.assertEqual(items['保存重开'], '待复核')
        self.assertEqual(items['新样本'], '未登记')
        self.assertEqual(set(self.view([first,first])['F001']['独核'].values()), {'待核'})

    def test_failure_then_full(self):
        fixture.prepare(self.t)
        t = self.t
        code = t.p / s.CODE
        first = (code / 'app.py').read_text()
        (code / 'second.py').write_text("def units(x): return 'wrong'")
        self.assertFalse(t.act('run')[1])
        self.assertEqual(self.view()['F002']['本地'], '失败退修')
        (code / 'second.py').write_text(first)
        self.assertEqual(self.view()['F002']['本地'], '待核')
        self.assertTrue(t.act('run','修正第二项')[1])
        self.assertEqual(self.view()['F002']['本地'], '整批')
