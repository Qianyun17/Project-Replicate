"""Synthetic authority, actual status, issue revisions and journal."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_verified
import controller
import dispatch
import issue_workflow as issues
import rae
import receipt

digest = rae.s.digest


class Assist(unittest.TestCase):
    def setUp(self):
        fixture = test_verified.RealRun()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.finish()
        root = Path.cwd()
        with rae.single_writer():
            pass
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = Path(directory.name).resolve()
        self.db = store / 'events.sqlite3'
        files = rae.s.snapshot(fixture.p)
        binding = dict(project='Units', method='m', installation='i', target=digest(rae.v.target(files)))
        for mock in [patch.object(rae, 'ROOT', root), patch.object(rae, 'release', return_value='m'),
                     patch.object(receipt, 'installation_id', return_value='i'),
                     patch.object(dispatch, 'context', side_effect=lambda p, m: (rae.s.snapshot(p), binding))]:
            mock.start()
            self.addCleanup(mock.stop)
        ctx = dict(binding=binding, head=digest([]), not_before=1,
                   expires=int(time.time()) + 300, withdrawn=False)
        self.record = dict(ctx, directory=str(store), action='create', data={},
                           identity=[list(controller.identity(store, folder=True)[:2])])
        self.record.update(controller.run(rae, 'create', trusted_read=lambda: self.record))
        context = dict(root=str(root), method='m', project='Units', target=binding['target'],
                       snapshot=digest(files))
        grant = digest([dict(installation='i', context=context, no_trigger={},
                             raw_target=dispatch.audit.sha(files[rae.v.TARGET])), ctx['head']])
        self.record.update(action='status', data=dict(grant=grant, no_trigger={}))
        Path('private.txt').write_bytes(b'old')
        self.old = r = issues.record(root, 'Units', 'ok', 'error', ['private.txt'], category='复刻问题')
        Path('private.txt').write_bytes(b'new')
        issues.transition(root, r['id'], 1, 'fixed', 'new', ['private.txt'])
        t = r['time']
        self.row = dict(key=['actor', 'turn', 'cmd', 'part1'], source=digest('receipt'), code=0,
                        visible=True, kind='失败', basis=digest('assessment'), same_clock=True,
                        ended=[1, 2], fix=[3, 4], turn_end=[t+1, t+9],
                        refs=[[r['id'], 1, 'private.txt', r['evidence']['private.txt']]])
        self.packet = dict(ctx, mandate=digest('mandate'), scope=[self.row['key']], commands=[self.row])

    def run_status(self, callback):
        return controller.run(rae, 'status', trusted_read=lambda: self.record, command_read=callback)

    def rows(self):
        return self.run_status(lambda: self.packet)['辅助核对']['逐项']

    def test_matches(self):
        before = self.db.read_bytes()
        old = self.run_status(None)
        def read():
            self.assertEqual(dispatch.inspect(rae, 'Units'), self.packet['binding'])
            return self.packet
        now = self.run_status(read)
        report = now.pop('辅助核对')
        self.assertEqual(old, now)
        self.assertNotIn('private.txt', str(report))
        a, = report['逐项']
        self.assertEqual((a['外层退出'], a['首次匹配'], a['最新修订'], a['相对修复'], a['相对回合结束']),
                         ('零', 1, 2, '之后', '之前'))
        self.assertEqual(self.db.read_bytes(), before)

    def test_parts(self):
        for part, fields in enumerate([dict(code=1, kind='正常'), dict(visible=False),
                                       dict(code=2, basis=None), dict(kind='待核')], 2):
            other = dict(self.row, refs=[], **fields)
            other['key'] = self.row['key'][:3] + [str(part)]
            self.packet['scope'].append(other['key'])
            self.packet['commands'].append(other)
        rows = self.rows()
        self.assertEqual([r['受托判断'] for r in rows], ['失败', '正常', '待核', '待核', '待核'])
        self.assertEqual(rows[1]['外层退出'], '非零')
        self.assertEqual([r['登记'] for r in rows[2:]], ['待核'] * 3)
        self.packet['commands'][2]['refs'] = self.row['refs']
        self.assertEqual(self.rows()[0]['登记'], '待核')

    def test_time(self):
        t = self.old['time']
        for change in [dict(same_clock=False), dict(fix=[t, t+1]), dict(ended=None),
                       dict(fix=[t-1, t]), dict(fix=[2, 1]), dict(ended=[1, t])]:
            with patch.dict(self.row, change):
                self.assertEqual(self.rows()[0]['相对修复'], '未知')

    def test_evidence(self):
        tag = self.rows()[0]['定位']
        ref, = self.row['refs']
        for i, v in enumerate(['I-000000000000', 2, 'other', digest('wrong')]):
            broken = ref.copy()
            broken[i] = v
            with patch.dict(self.row, refs=[broken]):
                self.assertNotIn('首次匹配', self.rows()[0])
        r = issues.record(Path.cwd(), 'Units', 'tag only', tag, ['private.txt'], category='复刻问题')
        self.assertEqual(self.rows()[0]['登记'], '待核')
        self.row['refs'] = []
        self.assertEqual(self.rows()[0]['候选'], [r['id']])
        self.assertEqual(self.rows()[0]['登记'], '待核')

    def test_drift(self):
        original = self.run_status(None)
        def pending(fn):
            status = self.run_status(fn)
            self.assertEqual(status.pop('辅助核对'), dict(状态='待核'))
            self.assertEqual(status, original)
        pending(lambda: 1/0)
        for fields in [dict(scope=self.packet['scope'] * 2, commands=[self.row]*2),
                       dict(scope=[]), dict(binding=dict(self.packet['binding'], installation='j')),
                       dict(head=digest('stale')), dict(expires=1), dict(withdrawn=True)]:
            pending(lambda: dict(self.packet, **fields))
        for update in [dict(withdrawn=True), dict(commands=[])]:
            pending(iter([self.packet, dict(self.packet, **update)]).__next__)
        self.record['withdrawn'] = True
        self.assertRaises(ValueError, self.run_status, lambda: self.packet)
        self.record['withdrawn'] = False
        changed = iter([False, True])
        def alter():
            if next(changed):
                issues.transition(Path.cwd(), self.old['id'], 2, 'verified', 'checked', ['private.txt'])
            return self.packet
        self.assertEqual(self.run_status(alter)['辅助核对'], dict(状态='待核'))
        self.assertEqual(self.rows()[0]['最新修订'], 3)

    def test_repeated_attachment(self):
        root = Path.cwd()
        r = issues.record(root, 'Units', 'same', 'same', ['private.txt'], category='复刻问题')
        for i, state in enumerate(['fixed', 'verified', 'closed'], 1):
            issues.transition(root, r['id'], i, state, state, ['private.txt'])
        self.row['refs'] = [[r['id'], rev, 'private.txt', r['evidence']['private.txt']]
                            for rev in (4, 2, 3, 1)]
        result, = self.rows()
        self.assertEqual(result['登记'], '有据对应')
        self.assertEqual((result['首次匹配'], result['最新修订']), (1, 4))
        self.row['refs'].append(self.row['refs'][0])
        self.assertEqual(self.rows()[0]['登记'], '待核')
