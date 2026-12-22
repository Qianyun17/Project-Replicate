import concurrent.futures
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

import issue_workflow as w


class Classify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r = Path(tmp.name).resolve()
        self.name = '单位 A'
        self.board = self.r / '00 工作台/README.md'
        self.board.parent.mkdir()
        self.folder = self.r / '04 复刻项目总站' / self.name
        self.status = self.folder / '00 项目管理/当前进度.md'
        self.target = self.status.parent / '执行/目标.json'
        self.target.parent.mkdir(parents=True)
        self.status.write_text('progress')
        self.data = dict(名称=self.name, 版本=6, 请求='replicate', 链接='https://example.invalid/a')
        self.target.write_text(json.dumps(self.data))
        href = quote(self.status.relative_to(self.r).as_posix())
        self.line = f'- [{self.name}](../{href}) · test\n'
        self.board.write_text(self.line, encoding='utf8')
        for f in ('business', 'private'):
            (self.r / f).write_text(f)

    def add(self, **kwargs):
        return w.record(self.r, self.name, 'issue', 'details', [], **kwargs)

    def rows(self):
        with w.read_db(self.r) as db:
            return list(db.execute('SELECT * FROM events ORDER BY seq'))

    def test_default_and_conflicts(self):
        self.assertEqual(self.add()['category'], '复刻问题')
        for c in ('未分类', '体系问题', '复刻问题'):
            self.assertEqual(self.add(category=c)['category'], c)
        self.assertEqual(w.record(self.r, '../bad', 'T', 'D', [])['category'], '未分类')
        for line in ['', self.line * 2, self.line.replace('%20', '+'), self.line + self.line.lower()]:
            self.board.write_text(line, encoding='utf8')
            self.assertEqual(self.add()['category'], '未分类')
        self.board.write_text(self.line, encoding='utf8')
        for data in ('{', json.dumps(dict(self.data, 名称='X')), json.dumps(dict(self.data, 链接='relative'))):
            self.target.write_text(data)
            self.assertEqual(self.add()['category'], '未分类')

    def test_closed(self):
        k = self.add(category='未分类', candidate_confirmation=True)['id']
        for n, state in enumerate(['fixed','verified','closed'], 1):
            old = w.transition(self.r, k, n, state, state, ['business'])
        before = self.rows()
        with self.assertRaises(ValueError):
            w.classify(self.r, k, 4, '复刻问题', 'missing', [])
        (self.r/'business').write_text('changed')
        with self.assertRaises(ValueError):
            w.classify(self.r, k, 4, '复刻问题', 'bad', ['private'])
        (self.r/'business').write_text('business')
        row = w.classify(self.r, k, 4, '复刻问题', 'private notes', ['private'])
        self.assertEqual(before, self.rows()[:-1])
        self.assertEqual(row['state'], 'closed')
        self.assertTrue(row['candidate_confirmation'])
        self.assertEqual(row['evidence'], old['evidence'])
        self.assertEqual(w.local_index(self.r)['projects'][self.name][0]['category'], '复刻问题')
        self.assertFalse(w.status(self.r)[0]['attention'])
        (self.r/'private').unlink()
        now = w.status(self.r)[0]
        self.assertTrue(now['attention'] and now['evidence_current'])
        self.assertFalse(now['category_evidence_current'])
        with self.assertRaises(ValueError):
            w.classify(self.r, k, 5, '体系问题', 'again', ['business'])
        with self.assertRaises(ValueError):
            w.share(self.r, k, '复刻问题', 'public')
        w.share(self.r, k, '复刻问题', 'public', 'Demo')
        text = (self.r/'04 复刻项目总站/Demo/问题与修复'/k/'5.md').read_text(encoding='utf8')
        self.assertNotIn('private', text)
        self.assertNotIn(self.name, text)

    def test_race_and_rollback(self):
        k = self.add(category='未分类')['id']
        w.transition(self.r, k, 1, 'open', 'progress', ['business'])
        def change():
            return w.classify(self.r, k, 2, '体系问题', 'reason', ['private'])
        with patch.object(w, '_write_json', side_effect=OSError('full')), self.assertRaises(ValueError):
            change()
        self.assertEqual(len(self.rows()), 2)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(change) for _ in range(2)]
        self.assertEqual(sum(isinstance(j.exception(),ValueError) for j in jobs), 1)
        self.assertEqual(len(self.rows()), 3)
        self.assertNotIn('progress_from', w.status(self.r)[0])

    def test_missing_registration(self):
        self.status.unlink()
        row = self.add()
        self.assertEqual(row['category'], '未分类')
        with self.assertRaises(ValueError):
            w.classify(self.r, row['id'], 1, '复刻问题', 'reason', ['private'])
        self.assertEqual(w.classify(self.r, row['id'], 1, '体系问题', 'reason', ['private'])['evidence'], {})

    def test_no_self_reference(self):
        k = self.add(category='未分类')['id']
        index = self.r / '.local/issue-workflow/issue-index.json'
        db = self.r / '.local/issue-workflow/issues.db'
        before = self.rows(), index.read_bytes()
        for f in (index, db):
            with self.assertRaises(ValueError):
                w.classify(self.r, k, 1, '复刻问题', 'unstable', [f])
            self.assertEqual(before, (self.rows(), index.read_bytes()))

    def test_target_redirect_and_duplicate(self):
        self.target.write_text('{"名称":"X",'+json.dumps(self.data)[1:])
        self.assertEqual(self.add()['category'], '未分类')
        other = self.r / 'other'
        other.write_text(json.dumps(self.data))
        self.target.unlink()
        try:
            self.target.symlink_to(other)
        except OSError:
            return
        self.assertEqual(self.add()['category'], '未分类')
