"""Reuse actual failed probe chains; no product or external service required."""
from pathlib import Path
import unittest
from unittest.mock import patch

import test_route38 as route
import issue_actions as actions
import issue_workflow as issues
from test_route38 import rae, s, v


class IssueActions(unittest.TestCase):
    act = route.Route.act
    put = route.Route.put
    check = route.Route.check
    script = route.Route.script
    prepare_two = route.Route.prepare_two
    ready = route.Route.ready

    def setUp(self):
        route.Route.setUp(self)
        route.Route.twice(self)
        self.root = Path.cwd()
        self.path = self.p / v.history(4)
        rae.write(Path(s.BOARD_HOLDS), {})
        rae.write(rae.INSTALL, {'方法':'fixture'})
        for mock in (patch.object(rae, 'ROOT', self.root), patch.object(rae, 'release', return_value='fixture')):
            mock.start()
            self.addCleanup(mock.stop)

    def view(self):
        return actions.preview(self.root, 'Units', s.snapshot(self.p))

    def rows(self):
        with issues.connect(self.root):
            pass
        report = self.view()
        self.assertNotIn('待核', report)
        return report['记录']

    def record(self, item, **args):
        return actions.record(self.root, 'Units', item['标记'], item['现场摘要'],
                              title='探针结果不符', detail='换算不是70，修复后复测', **args)

    def test_replay_and_readback(self):
        a, b = self.rows()
        out, _ = self.act('status')
        self.assertEqual(out['失败交回']['标记'], b['标记'])
        self.assertEqual(out['失败登记核对']['记录'], [a, b])
        self.assertIn('本步', out['经验参考'])
        self.assertEqual(v.read(s.snapshot(self.p), v.history(4))[0]['退出码'], 0)
        row = self.record(a)['历史'][0]
        self.assertEqual(self.record(a), dict(新增=False, 历史=[row]))
        with self.assertRaises(ValueError):
            self.record(b)
        _, b = self.rows()
        result = self.record(b, issue=row['id'], revision=1)
        self.assertEqual([r['revision'] for r in result['历史']], [1, 2])
        self.script(4, "print({'F001':'70'})")
        self.assertTrue(self.act('run', '修正因子')[1])
        self.assertEqual([r['标记命中'] for r in self.rows()], [[row['id']]] * 2)
        for r in result['历史']:
            self.assertEqual(issues.evidence(self.root, r['evidence']), r['evidence'])
        self.assertTrue((self.root / '.local/issue-workflow/issue-index.json').is_file())

    def test_old_path_and_closed(self):
        key = issues.record(self.root, 'Units', '旧', '旧记录', [self.path])['id']
        a, b = self.rows()
        with self.assertRaises(ValueError):
            self.record(a)
        self.record(a, issue=key, revision=1)
        for revision, state in enumerate(('fixed', 'verified', 'closed'), 2):
            issues.transition(self.root, key, revision, state, '仅夹具', [self.path])
        self.assertEqual(self.record(a)['历史'][-1]['state'], 'closed')
        with self.assertRaises(ValueError):
            self.record(self.rows()[1], issue=key, revision=5)

    def test_no_authority_from_text(self):
        self.assertIn('待核', self.view())
        a, b = self.rows()
        with rae.single_writer(), self.assertRaises(ValueError):
            self.record(a)
        for path, body in ((s.HOLD, '暂停'), (rae.intake.NOTE, '撤回委托')):
            p = self.p / path
            p.write_text(body, encoding='utf8')
            with self.assertRaises(ValueError):
                self.record(a)
            p.unlink()
        rae.write(Path(s.BOARD_HOLDS), {'Units':'暂停'})
        with self.assertRaises(ValueError):
            self.record(a)
        self.assertEqual(issues.status(self.root), [])

    def test_conflicting_evidence(self):
        a, b = self.rows()
        p = self.root / '.local/issue-workflow/attempts' / (a['标记'].split()[-1] + '.json')
        p.parent.mkdir()
        p.write_bytes(b'old')
        with self.assertRaises(ValueError):
            self.record(a)
        self.assertEqual(p.read_bytes(), b'old')
        self.assertEqual(issues.status(self.root), [])

    def test_ambiguous_and_unknown(self):
        a, b = self.rows()
        for title in ('one', 'two'):
            issues.record(self.root, 'Units', title, a['标记'], [self.path])
        with self.assertRaises(ValueError):
            self.record(a)
        self.assertEqual(len(issues.status(self.root)), 2)
        self.path.write_bytes(b'[]')
        self.assertEqual(self.view()['待核阶段'], [4])
        with self.assertRaises(ValueError):
            self.record(b)

    def test_reinstalled_and_forged_note(self):
        a, b = self.rows()
        with self.assertRaises(ValueError):
            actions.record(self.root, 'Units', a['标记'], a['现场摘要'],
                           title='检查', detail='详情\n' + b['标记'])
        rae.write(rae.INSTALL, {'方法':'fixture','安装代号':2})
        with self.assertRaises(ValueError):
            self.record(a)
        self.assertEqual(issues.status(self.root), [])

    def auto(self, rows):
        with rae.single_writer():
            return actions.after_run(self.root, 'Units', 4, rows[:-1], rows[-1])

    def test_auto_and_retry(self):
        self.rows()
        both = v.read(s.snapshot(self.p), v.history(4))
        with self.assertRaises(ValueError):
            self.auto(both)  # No inference from unrecorded history.
        rae.write(self.path, both[:1])
        self.assertIn('已核登记', self.auto(both[:1]))
        self.assertIn('已核原号', self.auto(both[:1]))
        rae.write(self.path, both)
        self.assertIn('已核续记', self.auto(both))
        first, second = rae.intake.issue_history(self.root, 'Units')
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(second['revision'], 2)
        self.assertEqual(issues.evidence(self.root, first['evidence']), first['evidence'])
        self.assertEqual(second['state'], 'open')
        self.assertEqual(self.auto([{'通过': True}]), '')
        self.assertEqual(self.auto([{'通过': False, '撤除成品': '未运行'}]), '')

    def test_auto_conflict(self):
        a, b = self.rows()
        both = v.read(s.snapshot(self.p), v.history(4))
        self.assertEqual(self.auto([both[0], dict(both[-1], 通过=0)]), '')
        for item in ([both[-1]], [dict(both[0], 时间=1), both[-1]]):
            with self.assertRaises(ValueError):
                self.auto(item)
        for title in ('甲', '乙'):
            issues.record(self.root, 'Units', title, a['标记'], [self.path])
        with self.assertRaises(ValueError):
            self.auto(both)
        self.assertEqual(len(rae.intake.issue_history(self.root, 'Units')), 2)

    def test_auto_stop_index_failure(self):
        self.rows()
        rows = v.read(s.snapshot(self.p), v.history(4))[:1]
        rae.write(self.path, rows)
        saved = self.path.read_bytes()
        with patch.object(issues, 'local_index', side_effect=OSError('index unavailable')):
            with self.assertRaisesRegex(ValueError, '索引'):
                self.auto(rows)
        self.assertEqual(self.path.read_bytes(), saved)
        (self.p / s.HOLD).write_text('paused', encoding='utf8')
        with self.assertRaises(ValueError):
            self.auto(rows)
        self.assertEqual(issues.status(self.root), [])

    def test_auto_closed(self):
        self.rows()
        rows = v.read(s.snapshot(self.p), v.history(4))
        rae.write(self.path, rows[:1])
        self.auto(rows[:1])
        old, = issues.status(self.root, 'Units')
        for i, state in enumerate(('fixed','verified','closed'), 1):
            issues.transition(self.root, old['id'], i, state, '测试', old['evidence'])
        rae.write(self.path, rows)
        with self.assertRaises(ValueError):
            self.auto(rows)
        self.assertEqual(issues.status(self.root)[0]['state'], 'closed')


class RunIntegration(unittest.TestCase):
    setUp = route.Route.setUp
    act = route.Route.act
    put = route.Route.put
    check = route.Route.check
    script = route.Route.script
    prepare_two = route.Route.prepare_two
    ready = route.Route.ready

    def test_index_error_keeps_failed_run(self):
        import contextlib
        import io
        self.ready()
        self.script(4, "print({'F001':'63'})")
        root = Path.cwd()
        with issues.connect(root):
            pass
        rae.write(Path(s.BOARD_HOLDS), {})
        rae.write(rae.INSTALL, {'方法':'fixture'})
        error = io.StringIO()
        with (patch.object(rae, 'ROOT', root), patch.object(rae, 'release', return_value='fixture'),
              patch.object(issues, 'local_index', side_effect=OSError('private-index-error')),
              contextlib.redirect_stderr(error), rae.single_writer()):
            _, ok = rae.advance(self.p, 'run', record_failure=True)
        self.assertFalse(ok)
        self.assertIn('登记待核', error.getvalue())
        self.assertNotIn('private-index-error', error.getvalue())
        row, = v.read(s.snapshot(self.p), v.history(4))
        self.assertFalse(row['通过'])
        self.assertEqual(row['退出码'], 0)
        self.assertEqual(issues.status(root), [])
