import importlib.util
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
import json

spec = importlib.util.spec_from_file_location('issue_workflow', Path(__file__).parents[3] / '00 工作台/系统配置/issue_workflow.py')
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


class IssueIndexTests(unittest.TestCase):
    def test_local_history_and_public_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'proof').write_text('secret proof')
            a = w.record(root, 'private A', 'secret title', 'secret detail', ['proof'], '复刻问题')
            b = w.record(root, 'private B', 'other', 'private', [], '复刻问题')
            w.transition(root, a['id'], 1, 'fixed', 'secret fix', ['proof'])
            index = root / '.local/issue-workflow/issue-index.json'
            raw = index.read_text(encoding="utf8")
            self.assertIn('private A', raw)
            self.assertIn('"fixed"', raw)
            self.assertIn('"open"', raw)
            self.assertNotIn('secret detail', raw)
            self.assertNotIn('secret proof', raw)
            self.assertEqual(w.public_list(root, 'Published')['state'], 'empty')
            w.share(root, a['id'], '复刻问题', 'Public first', 'Published')
            w.share(root, b['id'], '复刻问题', 'Public second', 'Published')
            published = w.public_list(root, 'Published')
            self.assertEqual(len(published['issues']), 2)
            self.assertNotIn('private A', (root / '04 复刻项目总站/Published/问题与修复/index.json').read_text(encoding="utf8"))
            w.transition(root, a['id'], 2, 'verified', 'secret verification', ['proof'])
            self.assertEqual(next(x for x in w.public_list(root, 'Published')['issues'] if x['id'] == a['id'])['revision'], 2)
            w.share(root, a['id'], '复刻问题', 'Public verified', 'Published')
            self.assertEqual(next(x for x in w.public_list(root, 'Published')['issues'] if x['id'] == a['id'])['revision'], 3)
            self.assertIn('revision 1', (root / '04 复刻项目总站/Published/问题与修复' / a['id'] / '3.md').read_text(encoding="utf8"))
            (root / '04 复刻项目总站/Published/问题与修复' / a['id'] / '3.md').write_text('tampered')
            with self.assertRaises(ValueError):
                w.public_list(root, 'Published')

    def test_missing_public_index_is_unknown_and_reindex_rebuilds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = w.record(root, 'A', 'title', 'detail', [], '体系问题', True)
            index = root / '.local/issue-workflow/issue-index.json'
            index.unlink()
            self.assertTrue(w.local_index(root)['projects']['A'][0]['candidate_confirmation'])
            self.assertEqual(w.local_index(root)['projects']['A'][0]['category'], '体系问题')
            with self.assertRaisesRegex(ValueError, '类别'):
                w.share(root, row['id'], '复刻问题', 'public', 'P')
            row = w.record(root, 'A', 'product', 'detail', [], '复刻问题')
            w.share(root, row['id'], '复刻问题', 'public', 'P')
            (root / '04 复刻项目总站/P/问题与修复/index.json').unlink()
            self.assertEqual(w.public_list(root, 'P')['state'], 'unknown_missing_index')

    def test_concurrent_add_keeps_every_index_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with ThreadPoolExecutor(max_workers=6) as pool:
                rows = list(pool.map(lambda _: w.record(root, 'A', 'title', 'detail', []), range(12)))
            index = json.loads((root / '.local/issue-workflow/issue-index.json').read_text(encoding="utf8"))
            self.assertEqual({r['id'] for r in rows}, {r['id'] for r in index['projects']['A']})

    def test_read_only_missing_db_and_first_registration_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, '状态未知'):
                w.status(root, 'A')
            self.assertFalse((root / '.local').exists())
            a = w.record(root, 'A', 'first', 'detail', [])
            w.record(root, 'B', 'other', 'detail', [])
            c = w.record(root, 'A', 'third', 'detail', [])
            w.transition(root, a['id'], 1, 'fixed', 'repair', [self._proof(root)])
            self.assertEqual([a['id'], c['id']], [r['id'] for r in w.status(root, 'A')])

    @staticmethod
    def _proof(root):
        (root / 'proof').write_text('proof')
        return 'proof'

    def test_public_index_wrong_issue_path_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = w.record(root, 'A', 't', 'd', [], '复刻问题')
            w.share(root, row['id'], '复刻问题', 'public', 'P')
            path = root / '04 复刻项目总站/P/问题与修复/index.json'
            data = json.loads(path.read_text(encoding="utf8"))
            data['issues'][0]['id'] = 'I-000000000000'
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                w.public_list(root, 'P')

    def test_bad_public_path_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('../bad', 'a/b', 'a\\b', '.'):
                with self.assertRaises(ValueError):
                    w.public_list(root, name)
            (root / '.local/issue-workflow').mkdir(parents=True)
            try:
                (root / '.local/issue-workflow/issue-index.json').symlink_to(root)
            except OSError:
                self.skipTest('native symlinks unavailable')
            with self.assertRaises(ValueError):
                w.record(root, 'A', 't', 'd', [])


if __name__ == '__main__':
    unittest.main()
