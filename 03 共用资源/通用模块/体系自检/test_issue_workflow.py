import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('issue_workflow', Path(__file__).parents[3] / '00 工作台/系统配置/issue_workflow.py')
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


class IssueWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / 'proof.txt').write_text('actual test output')

    def add(self, project='A'):
        return w.record(self.root, project, 'export broken', 'impact and closing condition', ['proof.txt'])

    def test_freeze_per_revision(self):
        r = w.record(self.root, 'A', 'x', 'y', ['proof.txt'], freeze=True)
        (self.root/'proof.txt').write_text('new')
        self.assertFalse(w.status(self.root)[0]['evidence_current'])
        new = w.transition(self.root, r['id'], 1, 'fixed', 'updated', ['proof.txt'], freeze=True)
        with w.connect(self.root) as db:
            self.assertEqual(w.check_history(self.root, db, r)['proof.txt'],
                             dict(当前相符=False, 本修订留存='相符'))
            self.assertEqual(w.frozen_bytes(db, new['evidence']['proof.txt']), b'new')
            db.execute('DELETE FROM frozen_evidence')
            self.assertEqual(w.check_history(self.root, db, r)['proof.txt']['本修订留存'], '缺失或不符')
        old = self.add()
        with w.read_db(self.root) as db:
            self.assertEqual(w.check_history(self.root, db, old)['proof.txt']['本修订留存'], '未留存')

    def test_no_freeze_without_real_proof(self):
        self.add()
        for names in ([], ['.local/issue-workflow/issues.db']):
            with self.assertRaises(ValueError):
                w.record(self.root, 'A', 'x', 'y', names, freeze=True)
        self.assertEqual(len(w.status(self.root)), 1)

    def test_setup_preserves_user_content_and_is_idempotent(self):
        (self.root / 'AGENTS.md').write_text('user instruction')
        w.setup(self.root)
        first = (self.root / 'AGENTS.md').read_bytes()
        w.setup(self.root)
        self.assertEqual(first, (self.root / 'AGENTS.md').read_bytes())
        self.assertTrue(first.startswith(b'user instruction'))
        self.assertEqual(len(w.status(self.root)), 0)

    def test_history_project_scope_and_stale_update(self):
        row = self.add(); self.add('B')
        w.transition(self.root, row['id'], 1, 'fixed', 'fix', ['proof.txt'])
        with self.assertRaises(ValueError):
            w.transition(self.root, row['id'], 1, 'fixed', 'stale', ['proof.txt'])
        self.assertEqual(w.status(self.root, 'A')[0]['revision'], 2)
        with w.connect(self.root) as db:
            self.assertEqual(db.execute('select count(*) from events where issue=?', (row['id'],)).fetchone()[0], 2)

    def test_handle_release(self):
        for open_db in (w.connect, w.read_db):
            with open_db(self.root) as db:
                db.execute('SELECT 1')
            with self.assertRaises(w.sqlite3.ProgrammingError):
                db.execute('SELECT 1')

    def test_cannot_skip_or_use_no_evidence(self):
        row = self.add()
        for state in ['verified', 'closed', 'fixed']:
            with self.assertRaises(ValueError):
                w.transition(self.root, row['id'], 1, state, 'claim', [])

    def test_close_drift_reopen(self):
        row = self.add()
        w.transition(self.root, row['id'], 1, 'fixed', 'fix', ['proof.txt'])
        w.transition(self.root, row['id'], 2, 'verified', 'actual regression', ['proof.txt'])
        (self.root / 'proof.txt').write_text('changed result')
        with self.assertRaises(ValueError):
            w.transition(self.root, row['id'], 3, 'closed', 'accept', [])
        (self.root / 'proof.txt').write_text('actual test output')
        w.transition(self.root, row['id'], 3, 'closed', 'accept', [])
        self.assertFalse(w.status(self.root)[0]['attention'])
        (self.root / 'proof.txt').unlink()
        self.assertTrue(w.status(self.root)[0]['attention'])
        w.transition(self.root, row['id'], 4, 'open', 'new failure', [])
        self.assertEqual(w.status(self.root)[0]['state'], 'open')

    def test_external_evidence_refused(self):
        with self.assertRaises(ValueError): w.evidence(self.root, ['../outside'])

    def test_symlink_refused_before_writing(self):
        target = self.root / 'user.md'; target.write_text('keep')
        try: (self.root / 'CLAUDE.md').symlink_to(target)
        except OSError: self.skipTest('native symlinks unavailable')
        with self.assertRaises(ValueError): w.setup(self.root)
        self.assertFalse((self.root / 'AGENTS.md').exists())
        self.assertEqual(target.read_text(), 'keep')

    def test_share_omits_private_notes_and_keeps_snapshots(self):
        row = w.record(self.root, 'PRIVATE PROJECT', 'PRIVATE TITLE', 'SECRET NOTE', ['proof.txt'], '体系问题')
        result = w.share(self.root, row['id'], '体系问题', 'Public summary')
        body = (self.root / result['path']).read_text()
        self.assertNotIn('PRIVATE', body)
        self.assertNotIn('SECRET', body)
        self.assertNotIn('proof.txt', body)
        self.assertIn('Public summary', body)
        self.assertEqual(w.share(self.root, row['id'], '体系问题', 'Public summary'), result)
        with self.assertRaises(ValueError):
            w.share(self.root, row['id'], '体系问题', 'different')
        w.transition(self.root, row['id'], 1, 'fixed', 'PRIVATE FIX', ['proof.txt'])
        second = w.share(self.root, row['id'], '体系问题', 'Public fix')
        self.assertTrue((self.root / result['path']).exists())
        self.assertNotEqual(second['path'], result['path'])

    def test_replica_summary_uses_explicit_public_project(self):
        row = w.record(self.root, 'PRIVATE PROJECT', 'PRIVATE TITLE', 'SECRET NOTE', ['proof.txt'], '复刻问题')
        with self.assertRaises(ValueError):
            w.share(self.root, row['id'], '复刻问题', 'Public summary')
        result = w.share(self.root, row['id'], '复刻问题', 'Public summary', '公开项目 A')
        self.assertEqual(result['path'], '04 复刻项目总站/公开项目 A/问题与修复/' + row['id'] + '/1.md')
        original = (self.root / result['path']).read_bytes()
        self.assertNotIn(b'PRIVATE', original)
        self.assertNotIn(b'SECRET', original)
        self.assertEqual(w.share(self.root, row['id'], '复刻问题', 'Public summary', '公开项目 A'), result)
        with self.assertRaises(ValueError):
            w.share(self.root, row['id'], '复刻问题', 'changed summary', '公开项目 A')
        self.assertEqual((self.root / result['path']).read_bytes(), original)

    def test_replica_project_path_cannot_escape_or_redirect(self):
        row = w.record(self.root, 'Private', 'Title', 'Detail', [], '复刻问题')
        for name in ('../outside', 'a/b', 'a\\b', '.', '..', ' leading', 'trailing ', 'line\nbreak'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                w.share(self.root, row['id'], '复刻问题', 'Public', name)
        category = self.root / '04 复刻项目总站'
        category.mkdir(parents=True)
        try:
            (category / 'linked').symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest('native symlinks unavailable')
        with self.assertRaises(ValueError):
            w.share(self.root, row['id'], '复刻问题', 'Public', 'linked')
        self.assertFalse((self.root / row['id']).exists())

    def test_open_progress_is_not_a_fix(self):
        import json
        from unittest.mock import patch
        key = self.add()['id']
        index = self.root / '.local/issue-workflow/issue-index.json'
        def stored():
            with w.read_db(self.root) as db:
                return db.execute('SELECT data FROM events ORDER BY seq').fetchall(), index.read_bytes()
        before = stored()
        progress = self.root / 'progress.txt'
        progress.write_text('new observation')
        for note, files in [(' ', [progress.name]), ('missing', []), ('bad', ['missing'])]:
            with self.assertRaises(ValueError):
                w.transition(self.root, key, 1, 'open', note, files)
        with patch.object(w.os, 'replace', side_effect=OSError('index error')):
            with self.assertRaisesRegex(ValueError, '索引写入失败'):
                w.transition(self.root, key, 1, 'open', 'attempt', [progress.name])
        self.assertEqual(stored(), before)
        w.transition(self.root, key, 1, 'open', 'alternative only', [progress.name])
        rows, data = stored()
        self.assertEqual(rows[:1], before[0])
        self.assertEqual([x['state'] for x in json.loads(data)['projects']['A'][0]['revisions']], ['open','open'])
        current, = w.status(self.root, 'A')
        self.assertTrue(current['attention'] and current['evidence_current'])
        self.assertEqual(current['progress_from'], 1)
        for state in ['closed','verified']:
            with self.assertRaises(ValueError):
                w.transition(self.root, key, 2, state, 'skip', [progress.name])
        self.assertEqual(stored(), (rows, data))
        progress.write_text('changed')
        self.assertFalse(w.status(self.root, 'A')[0]['evidence_current'])
        self.assertFalse((self.root / '05 问题与改进/复刻问题').exists())
        for rev, state in enumerate(['fixed','verified','closed'], 2):
            updated = w.transition(self.root, key, rev, state, 'test', ['proof.txt'])
            self.assertNotIn('progress_from', updated)

    def test_concurrent_progress_keeps_single_revision(self):
        from concurrent.futures import ThreadPoolExecutor
        key = self.add()['id']
        def update(n):
            try:
                return w.transition(self.root, key, 1, 'open', str(n), ['proof.txt'])['revision']
            except ValueError as exc:
                if '版本已变' not in str(exc):
                    raise
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(update, [1, 2]), [2, None])
        with w.read_db(self.root) as db:
            self.assertEqual(db.execute('SELECT revision FROM events ORDER BY seq').fetchall(), [(1,), (2,)])
