import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import issue_workflow as workflow
import post_issues


class PostIssues(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.name = 'Synthetic'
        self.proof = self.root / 'private-evidence.txt'
        self.proof.write_text('private body', encoding='utf8')
        self.legacy = self.root / '05 问题与改进/复刻问题/Synthetic.md'
        self.legacy.parent.mkdir(parents=True)
        self.legacy.write_bytes(b'legacy bytes')
        self.product = workflow.record(self.root, self.name, 'private title', 'private detail',
                                       [self.proof.name], '复刻问题')
        self.method = workflow.record(self.root, self.name, 'method', 'private source', [], '体系问题')

    def inspect(self):
        return post_issues.inspect_project(self.root, self.name)

    def publish_product(self, summary):
        return workflow.share(self.root, self.product['id'], '复刻问题', summary, self.name)

    def test_original_id_resolved_and_reopened_with_both_archives(self):
        first = self.publish_product('Public product issue')
        first_file = self.root / first['path']
        first_bytes = first_file.read_bytes()
        workflow.share(self.root, self.method['id'], '体系问题', 'Public method issue')
        for number, state in enumerate(('fixed', 'verified', 'closed'), 1):
            workflow.transition(self.root, self.product['id'], number, state, 'private note',
                                [] if state == 'closed' else [self.proof.name])
        self.publish_product('Public fix and verified result')
        view = self.inspect()
        self.assertEqual(view['local_issues'][0]['status_label'], '已解决')
        self.assertEqual(view['system_issues'][0]['public_revision'], 1)
        self.assertEqual(view['legacy_paths'], [self.legacy.relative_to(self.root).as_posix()])

        workflow.transition(self.root, self.product['id'], 4, 'open', 'private recurrence', [self.proof.name])
        pending = self.inspect()
        self.assertIn(dict(code='public_revision_pending', id=self.product['id']), pending['gaps'])
        self.publish_product('Public recurrence')
        view = self.inspect()
        self.assertEqual(view['local_issues'][0]['status_label'], '未解决')
        self.assertEqual(view['issues'][0]['id'], self.product['id'])
        self.assertEqual([row['revision'] for row in view['issues'][0]['published_revisions']], [1, 4, 5])
        with workflow.read_db(self.root) as db:
            history = [json.loads(raw) for (raw,) in db.execute(
                'SELECT data FROM events WHERE issue=? ORDER BY revision', (self.product['id'],))]
        self.assertEqual([row['state'] for row in history], ['open', 'fixed', 'verified', 'closed', 'open'])
        self.assertEqual(first_file.read_bytes(), first_bytes)
        self.assertEqual(self.legacy.read_bytes(), b'legacy bytes')
        serial = json.dumps(view, ensure_ascii=False)
        for secret in ('private title', 'private detail', 'private note', 'private recurrence',
                       self.proof.name, 'private body'):
            self.assertNotIn(secret, serial)

    def test_missing_and_tampered_index_are_read_only(self):
        initial = self.inspect()
        self.assertEqual(initial['state'], 'unknown_missing_index')
        self.assertIn(dict(code='legacy_product_history'), initial['gaps'])
        self.assertFalse((self.root / '04 复刻项目总站').exists())
        snapshot = self.root / self.publish_product('Public summary')['path']
        snapshot.write_text('tampered', encoding='utf8')
        prior = {path: path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        view = self.inspect()
        self.assertEqual(view['state'], 'unknown_invalid')
        self.assertEqual(view['issues'], [])
        self.assertIn(dict(code='invalid_product_archive'), view['gaps'])
        self.assertEqual({path: path.read_bytes() for path in self.root.rglob('*') if path.is_file()}, prior)
        with self.assertRaises(ValueError):
            self.publish_product('Public summary')

    def test_index_write_retry_preserves_previous_snapshot(self):
        snapshot = self.root / self.publish_product('First')['path']
        previous = snapshot.read_bytes()
        workflow.transition(self.root, self.product['id'], 1, 'fixed', 'fix', [self.proof.name])
        with patch.object(workflow, '_write_json', side_effect=OSError('fixture')), self.assertRaises(OSError):
            self.publish_product('Second')
        self.assertEqual(self.inspect()['state'], 'unknown_invalid')
        self.publish_product('Second')
        self.assertEqual(self.inspect()['issues'][0]['revision'], 2)
        self.assertEqual(snapshot.read_bytes(), previous)

    def test_drift_retains_closed_revision_for_followup(self):
        for number, state in enumerate(('fixed', 'verified', 'closed'), 1):
            workflow.transition(self.root, self.product['id'], number, state, 'fixture',
                                [] if state == 'closed' else [self.proof.name])
        self.proof.write_text('changed', encoding='utf8')
        view = self.inspect()
        self.assertIn(dict(code='evidence_unverified', id=self.product['id']), view['gaps'])
        row = view['local_issues'][0]
        self.assertEqual((row['state'], row['revision'], row['attention']), ('closed', 4, True))
        self.assertEqual(row['status_label'], '已结案，复验证据待核')

    def test_missing_ledger_returns_gap_without_creating_files(self):
        with tempfile.TemporaryDirectory() as empty:
            root = Path(empty)
            view = post_issues.inspect_project(root, self.name)
            self.assertIn(dict(code='local_ledger_unavailable'), view['gaps'])
            self.assertEqual(list(root.iterdir()), [])
