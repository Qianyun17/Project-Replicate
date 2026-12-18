import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('issue_workflow', Path(__file__).parents[1] / 'issue_workflow.py')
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
        row = w.record(self.root, 'PRIVATE PROJECT', 'PRIVATE TITLE', 'SECRET NOTE', ['proof.txt'])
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
        row = w.record(self.root, 'PRIVATE PROJECT', 'PRIVATE TITLE', 'SECRET NOTE', ['proof.txt'])
        with self.assertRaises(ValueError):
            w.share(self.root, row['id'], '复刻问题', 'Public summary')
        result = w.share(self.root, row['id'], '复刻问题', 'Public summary', '公开项目 A')
        self.assertEqual(result['path'], '05 问题与改进/复刻问题/公开项目 A/' + row['id'] + '/1.md')
        original = (self.root / result['path']).read_bytes()
        self.assertNotIn(b'PRIVATE', original)
        self.assertNotIn(b'SECRET', original)
        self.assertEqual(w.share(self.root, row['id'], '复刻问题', 'Public summary', '公开项目 A'), result)
        with self.assertRaises(ValueError):
            w.share(self.root, row['id'], '复刻问题', 'changed summary', '公开项目 A')
        self.assertEqual((self.root / result['path']).read_bytes(), original)

    def test_replica_project_path_cannot_escape_or_redirect(self):
        row = self.add()
        for name in ('../outside', 'a/b', 'a\\b', '.', '..', ' leading', 'trailing ', 'line\nbreak'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                w.share(self.root, row['id'], '复刻问题', 'Public', name)
        category = self.root / '05 问题与改进/复刻问题'
        category.mkdir(parents=True)
        (category / 'linked').symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            w.share(self.root, row['id'], '复刻问题', 'Public', 'linked')
        self.assertFalse((self.root / row['id']).exists())
