import copy
import json
import unittest

from test_verified import rae, stage
import controller
import argv_edges


class Origins(unittest.TestCase):
    def setUp(self):
        self.features = {'F001': {'样本': {'正常': {'输入': 'old'}}}}
        self.plan = dict(id='L1', feature='F001', case='新样本', input='ff20', expected='secret')
        self.actual = (['-x', ''], b'\xff ', b'')
        self.source = dict(id='L1', row='', actor='R', question='Q', point='compare lengths',
                           time=10, final='a'*64, origin='独审', input=controller.sample_digest(self.actual))
        self.args = dict(binding={'project': 'Units'}, head='c'*64, frozen='b'*64, current='b'*64,
                         proposals=[self.source], history=[], covered=True, as_of=11,
                         decode=lambda feature, raw: (['-x', ''], bytes.fromhex(raw), b''))

    def report(self, plans=None, **kw):
        return controller.sample_origins(plans or [self.plan], self.features, **{**self.args, **kw})

    def test_exact_inputs_and_private_projection(self):
        known = [('a', '开发', (['-x', ''], b'\xff', b'')),
                 ('b', '退修', (['-x', ''], b'\xff ', b'other file or state')),
                 ('c', '曝光', (['-x'], b'\xff ', b''))]
        report = self.report(history=known)
        row, = report['逐题']
        self.assertEqual(row['仅同参'], ['a','b'])
        self.assertEqual(row['对照'], '列明范围未命中')
        self.assertIn('未命中不证明未见', report['限制'])
        for text in ('secret', 'compare lengths', 'other file or state'):
            self.assertNotIn(text, json.dumps(report))
        known.append(('old','退修',self.actual))
        self.assertEqual(self.report(history=known)['逐题'][0]['对照'], '只算回归')
        self.assertIn('controller.sample_origins', rae.SAMPLE_SELECTION)

    def test_missing_conflicts_and_coverage(self):
        for key in self.source:
            incomplete = self.source.copy()
            del incomplete[key]
            self.assertEqual(self.report(proposals=[incomplete])['逐题'][0]['对照'], '待核', key)
        for opts in (dict(proposals=[{'count': 1}]), dict(proposals=[self.source]*2),
                     dict(proposals=[dict(self.source, origin='实现者')]), dict(as_of=9),
                     dict(history=[('bad','开发',None)]), dict(covered=False), dict(current=None)):
            self.assertEqual(self.report(**opts)['逐题'][0]['对照'], '待核')
        self.plan['input'] = 'ff'
        self.assertEqual(self.report()['逐题'][0]['来源'], '提案输入冲突')
        self.plan['input'] = 'bad hex'
        self.assertEqual(self.report()['逐题'][0]['对照'], '待核')

    def test_reservation_snapshot_and_duplicate(self):
        self.source.update(origin='预留')
        row, = self.report(history=[('ref','保管',self.actual)])['逐题']
        self.assertEqual((row['来源'], row['对照']), ('预留材料对应','仅保管交集'))
        self.assertEqual(self.report(history=[('ref','开发',self.actual)])['逐题'][0]['对照'], '只算回归')
        before = self.report()
        self.assertEqual(self.report(current='1'*64)['逐题'][0]['对照'], '待核')
        self.features['F001']['样本']['正常']['输入'] = 'old2'
        self.assertNotEqual(self.report()['依据'], before['依据'])
        rows = self.report([self.plan,dict(self.plan,id='L2')])['逐题']
        self.assertEqual(rows[0]['同批交集'], [['L2','']])
        self.assertEqual(rows[1]['对照'], '待核')

    def test_group_overlap_and_swapped_proposals(self):
        spec = dict(prefix=[], batch=False, paths=False, limits=[5], combinations=[['old']])
        plans = [argv_edges.plan('F001','L1',[],spec,[]),dict(self.plan,case='正常',id='N')]
        saved = copy.deepcopy(plans)
        matrix = argv_edges.cases(self.features['F001']['样本'], **spec)
        self.assertNotIn(['old'], [r['argv'] for r in matrix])
        refs = [dict(self.source,row=r['id'],question=r['id'],
                     input=controller.sample_digest((r['argv'],b'',b''))) for r in matrix]
        history = [('fix','退修',(matrix[0]['argv'],b'',b''))]
        rows = self.report(plans, proposals=refs, history=history)['逐题']
        self.assertEqual([r['row'] for r in rows], [r['id'] for r in matrix])
        self.assertEqual([r['对照'] for r in rows], ['只算回归']+['列明范围未命中']*(len(rows)-1))
        refs[0]['row'], refs[1]['row'] = refs[1]['row'], refs[0]['row']
        changed = self.report(plans, proposals=refs)['逐题']
        self.assertEqual([r['来源'] for r in changed[:2]], ['提案输入冲突']*2)
        self.assertEqual(plans, saved)

    def test_converted_pins_and_reused_question(self):
        pins = {self.report(decode=lambda f, r: actual)['依据']
                for actual in (self.actual, (['-x',''], b'', b''), None)}
        self.assertEqual(len(pins), 3)
        plans = [self.plan, dict(self.plan, id='L2')]
        second = dict(self.source, id='L2', origin='预留')
        for changes in (dict(input='d'*64), dict(point='different'), dict(actor='other')):
            report = self.report(plans, proposals=[self.source, dict(second, **changes)])
            self.assertTrue(all(r['对照']=='待核' and r['来源']=='同题来源冲突' for r in report['逐题']))
        reused = self.report(plans[1:], proposals=[self.source, second])
        self.assertEqual(reused['逐题'][0]['来源'], '预留材料对应')
