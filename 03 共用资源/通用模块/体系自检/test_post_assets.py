"""Targeted checks with synthetic project trees and no product execution."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / '.agents/skills/rae-app-build/scripts'
sys.path.insert(0, str(SCRIPT))
import post_assets as assets


def write(root, path, data):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = data.encode('utf8') if isinstance(data, str) else json.dumps(data, ensure_ascii=False).encode('utf8')
    target.write_bytes(raw)
    return {'path': path, 'sha256': hashlib.sha256(raw).hexdigest()}


class PostAssets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.name = 'P900 合成明细'
        self.directory = self.root / assets.project.BASE / self.name
        self.review_path = f'{assets.REVIEWS}/{self.name}.json'
        row = dict(名称='同名功能', 用途='合成用途', 操作='查看', 实现='计算', 依赖='无',
                   验法='样例对照', 方式='复用', 开发='完成', 验收='通过', 人工='', 证据='声明')
        self.rows = {f'F{i:03d}': dict(row) for i in range(1, 7)}
        self.index = write(self.directory, assets.project.DATA, self.rows)
        write(self.directory, assets.verified.card(2), {'功能': {'F006': {'模板': 'M900', '模板版本': '1'}}})
        source = write(self.root, '03 共用资源/合成模块.py', 'raise RuntimeError("only hash")')
        test = write(self.root, '03 共用资源/合成核对.txt', '合成验法')
        self.catalog = {
            'M900': {'类型': '模块', '状态': '已验证', '名称': '合成模块', '版本': '1',
                     '适用': '合成项目', '例外': '其他场景待核', '接口': '输入和读回', '许可': '自有',
                     '依赖': '无', '复验': '不得从索引执行', '升级回退': '版本回退', '来源': '合成来源',
                     '源码': source['path'], '源码摘要': source['sha256'],
                     '测试': test['path'], '测试摘要': test['sha256']},
        }
        write(self.root, assets.resources.INDEX.as_posix(), self.catalog)
        self.code = write(self.directory, '04 程序源码/合成.py', 'raise RuntimeError("only hash")')
        self.copy = write(self.directory, '04 程序源码/副本.py', 'raise RuntimeError("only hash")')
        self.other = write(self.directory, '04 程序源码/项目专用.py', 'value = 42')
        self.proof = write(self.directory, '05 测试与验收/合成凭据.txt', '合成记录：调用与样例结果')
        self.review = {'schema_version': 1, 'project': self.name, 'feature_index': self.index, 'features': {
            'F001': self.decision('candidate', self.code),
            'F002': self.decision('candidate', self.copy),
            'F003': self.decision('candidate', self.other),
            'F004': self.decision('project_only', self.other),
            'F005': self.decision('recorded_adoption', self.code, asset='M900', version='1', use='copy'),
        }}
        write(self.root, self.review_path, self.review)

    def decision(self, state, source, **details):
        return dict(decision=state, source=source, evidence=dict(self.proof), reason='合成复核理由', **details)

    def inspect(self):
        return assets.inspect_project(self.root, self.name)

    def tree(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_index_cli_and_deduplication(self):
        before = self.tree()
        result = self.inspect()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['counts'], dict(total=6, unverified=1, project_only=1,
                                               candidate=3, recorded_adoption=1))
        self.assertEqual(result['warnings'], [])
        self.assertEqual(result['feature_index'], self.index)
        self.assertEqual(result['candidates'][self.code['sha256']],
                         dict(features=['F001', 'F002'], registered_matches=['M900']))
        self.assertEqual(result['candidates'][self.other['sha256']],
                         dict(features=['F003'], registered_matches=[]))
        self.assertEqual(result['features']['F004']['decision'], 'project_only')
        self.assertEqual(result['features']['F005']['source'], self.code)
        self.assertEqual(result['features']['F006']['decision'], 'unverified')
        self.assertEqual(result['features']['F006']['declared_asset']['asset'], 'M900')
        report = subprocess.check_output(
            [sys.executable, '-B', SCRIPT/'post_assets.py', self.root, self.name],
            cwd=self.root.parent, text=True)
        self.assertEqual(json.loads(report), result)
        self.assertEqual(self.tree(), before)

    def test_second_project_and_legacy_table(self):
        name = 'P901 合成对照'
        other = self.root / assets.project.BASE / name
        table = '\n'.join([assets.comparison.HEADER, '|---|---|---|---|---|---|',
                           '|F001|原版范围|本方结果|已实现|限定样例|测试记录|',
                           '|S001|技能说明|技能说明|待核|未测|说明|'])
        index = write(other, assets.comparison.NAME, table)
        source = write(other, self.code['path'], (self.directory / self.code['path']).read_text())
        proof = write(other, self.proof['path'], '第二个项目的合成依据')
        write(self.root, f'{assets.PUBLIC_REVIEWS}/{name}.json', {
            'schema_version': 1, 'project': name, 'feature_index': index,
            'features': {'F001': {**self.decision('candidate', source), 'evidence': proof}},
        })
        result = assets.inspect_project(self.root, name)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['counts']['total'], 1)
        self.assertEqual(result['features']['F001']['reported_acceptance'], '已实现')
        self.assertEqual(set(self.inspect()['candidates']) & set(result['candidates']), {source['sha256']})
        self.assertEqual(result['review_source'], f'{assets.PUBLIC_REVIEWS}/{name}.json')
        write(other, assets.project.DATA, '{broken')
        invalid = assets.inspect_project(self.root, name)
        self.assertEqual(invalid['status'], 'unavailable')
        self.assertEqual(invalid['features'], {})

    def test_changes_and_incompatible_version_remain_unverified(self):
        write(self.directory, self.code['path'], 'different bytes')
        result = self.inspect()
        self.assertEqual(result['features']['F001']['decision'], 'unverified')
        self.assertEqual(result['features']['F005']['decision'], 'unverified')
        self.assertEqual(result['candidates'][self.copy['sha256']]['features'], ['F002'])
        self.review['features']['F005'] = self.decision('recorded_adoption', self.copy,
                                                         asset='M900', version='2', use='copy')
        write(self.root, self.review_path, self.review)
        self.assertEqual(self.inspect()['features']['F005']['decision'], 'unverified')
        self.rows['F001']['名称'] = '变更功能'
        write(self.directory, assets.project.DATA, self.rows)
        result = self.inspect()
        self.assertEqual(result['counts']['unverified'], 6)
        self.assertEqual(result['candidates'], {})

    def test_catalog_drift_and_copy_mismatch(self):
        self.review['features']['F005']['source'] = self.other
        write(self.root, self.review_path, self.review)
        self.assertEqual(self.inspect()['counts']['recorded_adoption'], 0)
        write(self.root, self.catalog['M900']['测试'], '测试文件已改变')
        result = self.inspect()
        self.assertEqual(result['candidates'][self.code['sha256']]['registered_matches'], [])
        self.assertTrue(any('M900' in warning for warning in result['warnings']))

    def test_holds_missing_and_scoped_paths(self):
        self.assertEqual(assets.inspect_project(self.root, '../P900')['status'], 'unavailable')
        self.assertEqual(assets.inspect_project(self.root, 'P999')['status'], 'missing')
        write(self.root, assets.stage.BOARD_HOLDS, {'P900': '暂停'})
        result = self.inspect()
        self.assertEqual(result['status'], 'held')
        self.assertEqual(result['features'], {})
        write(self.root, assets.stage.BOARD_HOLDS, {})
        write(self.directory, assets.intake.NOTE, '用户要求暂停本项目。')
        self.assertEqual(self.inspect()['status'], 'held')
        write(self.directory, assets.intake.NOTE, '合成样例')
        for invalid in ('../外部.txt', '/absolute.txt', 'C:drive.txt', 'a\\b.txt', 'a//b.txt'):
            with self.subTest(invalid=invalid):
                self.review['features']['F001']['evidence']['path'] = invalid
                write(self.root, self.review_path, self.review)
                self.assertEqual(self.inspect()['features']['F001']['decision'], 'unverified')

    def test_link_to_other_project_does_not_supply_source(self):
        outside = write(self.root, 'other/outside.txt', '不属于此项目')
        link = self.directory / 'escape.txt'
        try:
            link.symlink_to(self.root / outside['path'])
        except OSError as error:
            if os.name == 'nt' and getattr(error, 'winerror', None) == 1314:
                self.skipTest('Windows symlink creation denied (winerror 1314)')
            raise
        self.review['features']['F001']['source'] = {**outside, 'path': 'escape.txt'}
        write(self.root, self.review_path, self.review)
        self.assertEqual(self.inspect()['features']['F001']['decision'], 'unverified')

    def test_corrupt_or_missing_reviews_do_not_promote_declarations(self):
        write(self.root, self.review_path, '{"schema_version":1,"schema_version":1}')
        self.assertEqual(self.inspect()['counts']['unverified'], 6)
        (self.root / self.review_path).unlink()
        self.assertEqual(self.inspect()['counts']['unverified'], 6)
        self.assertEqual(self.inspect()['warnings'], [])

    def test_public_lookup_ignores_local_records_and_refuses_private_evidence(self):
        public = f'{assets.PUBLIC_REVIEWS}/{self.name}.json'
        private = write(self.directory, '.local/secret.txt', '合成私文')
        decisions = {'F001': self.decision('project_only', self.code),
                     'F004': self.decision('candidate', self.other)}
        decisions['F004']['evidence'] = private
        write(self.root, public, {**self.review, 'features': decisions})
        self.assertEqual(self.inspect()['features']['F001']['decision'], 'candidate')
        result = assets.inspect_project(self.root, self.name, public_only=True)
        self.assertEqual(result['review_source'], public)
        self.assertEqual(result['features']['F001']['decision'], 'project_only')
        self.assertEqual(result['features']['F004']['decision'], 'unverified')
        self.assertEqual(result['counts']['recorded_adoption'], 0)
        self.assertNotIn('secret.txt', json.dumps(result))
        (self.root / self.review_path).unlink()
        self.assertEqual(self.inspect(), result)

    def test_adoption_reference_and_evidence_drift(self):
        self.review['features']['F005'] = self.decision('recorded_adoption', self.other,
                                                         asset='M900', version='1', use='reference')
        write(self.root, self.review_path, self.review)
        self.assertEqual(self.inspect()['features']['F005']['use'], 'reference')
        write(self.directory, self.proof['path'], '依据已改变')
        result = self.inspect()
        self.assertEqual(result['counts']['unverified'], 6)
        self.assertEqual(result['counts']['recorded_adoption'], 0)
