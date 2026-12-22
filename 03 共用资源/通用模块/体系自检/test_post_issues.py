import json
import os
import shutil
import subprocess
import sys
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

    def test_clean_clone_reads_public_system_association_and_original_history(self):
        method = workflow.record(self.root, 'private tenant', 'private title', 'private detail',
                                 [self.proof.name], '体系问题')
        key = method['id']
        first = workflow.share(self.root, key, '体系问题', 'Public open', related_project=self.name)
        self.assertIn('关联公开项目：' + self.name, (self.root / first['path']).read_text(encoding='utf8'))
        for revision, state in enumerate(('fixed', 'verified', 'closed'), 1):
            workflow.transition(self.root, key, revision, state, 'private step',
                                [] if state == 'closed' else [self.proof.name])
        workflow.share(self.root, key, '体系问题', 'Public verified resolution')
        workflow.transition(self.root, key, 4, 'open', 'private recurrence', [self.proof.name])
        workflow.share(self.root, key, '体系问题', 'Public recurrence')
        workflow.share(self.root, self.method['id'], '体系问题', '关联公开项目：' + self.name)

        # Stage a synthetic Git tree from explicit public files, without copying the private store.
        origin = self.root / 'public-origin'
        origin.mkdir()
        shutil.copytree(self.root / workflow.SYSTEM_FOLDER, origin / workflow.SYSTEM_FOLDER)
        for source, relative in (
            (Path(workflow.__file__), Path('00 工作台/系统配置/issue_workflow.py')),
            (Path(post_issues.__file__), Path('.agents/skills/rae-app-build/scripts/post_issues.py')),
        ):
            target = origin / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

        def git(*args):
            subprocess.run(['git', '-C', str(origin), *args], check=True, capture_output=True)

        git('init', '--template=')
        git('add', '--', '.')
        git('-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'public only')
        checkout = self.root / 'clean-clone'
        git('clone', '--local', '--template=', str(origin), str(checkout))
        self.assertFalse((checkout / '.local').exists())

        read = subprocess.check_output(
            [sys.executable, '-B', str(checkout / '00 工作台/系统配置/issue_workflow.py'),
             'public-system-history', key],
            cwd=checkout, text=True, encoding='utf8')
        view = json.loads(subprocess.check_output(
            [sys.executable, '-B', '-c',
             "import json; from pathlib import Path; from post_issues import inspect_project; "
             "print(json.dumps(inspect_project(Path.cwd(), 'Synthetic')))"],
            cwd=checkout, text=True, encoding='utf8',
            env={**os.environ, 'PYTHONPATH': str(checkout / '.agents/skills/rae-app-build/scripts')}))
        (system,) = view['system_issues']
        self.assertEqual(system, json.loads(read))
        self.assertEqual((system['id'], system['state'], system['revision']), (key, 'open', 5))
        self.assertEqual(system['association'], 'public')
        self.assertEqual([item['state'] for item in system['history']],
                         ['open', 'fixed', 'verified', 'closed', 'open'])
        self.assertEqual([item['revision'] for item in system['public_revisions']], [1, 4, 5])
        self.assertIn(dict(code='unattributed_system_history', count=1), view['gaps'])
        self.assertEqual(view['local_issues'], [])
        self.assertFalse((checkout / '.local').exists())
        self.assertFalse((checkout / self.proof.name).exists())
        for private in ('private tenant', 'private detail', 'private step', 'private recurrence'):
            self.assertNotIn(private, read)
            self.assertNotIn(private, json.dumps(view))

    def test_public_system_conflicting_project_and_history(self):
        key = self.method['id']
        workflow.share(self.root, key, '体系问题', 'Public open', related_project=self.name)
        workflow.transition(self.root, key, 1, 'fixed', 'private fix', [self.proof.name])
        with self.assertRaisesRegex(ValueError, '已关联其他公开项目'):
            workflow.share(self.root, key, '体系问题', 'Public fix', related_project='Other')
        latest = self.root / workflow.share(self.root, key, '体系问题', 'Public fix')['path']
        original = latest.read_text(encoding='utf8')
        latest.write_text(original.replace('revision 1：open', 'revision 1：fixed'), encoding='utf8')
        self.assertIn(dict(code='invalid_system_archive', id=key), self.inspect()['gaps'])
        with self.assertRaisesRegex(ValueError, '状态历史不符'):
            workflow.public_system_history(self.root, key)

    def test_missing_ledger_returns_gap_without_creating_files(self):
        with tempfile.TemporaryDirectory() as empty:
            root = Path(empty)
            view = post_issues.inspect_project(root, self.name)
            self.assertIn(dict(code='local_ledger_unavailable'), view['gaps'])
            self.assertEqual(list(root.iterdir()), [])
