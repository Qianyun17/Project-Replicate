"""Index a named project's asset decisions without writing or running project files."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import comparison
import intake
import project
import resources
import stage
import verified

MODULE = Path(__file__).resolve().parents[4] / '03 共用资源/通用模块/文件证据'
sys.path.insert(0, str(MODULE))
from evidence_files import check_reference, regular_file, scoped_path

PUBLIC_REVIEWS = '03 共用资源/项目资产索引'
REVIEWS = '03 共用资源/.local/项目资产'
PRIVATE_PARTS = {'.git', '.local', 'private', '本机独验', '.venv', '__pycache__'}
FEATURE_ID = re.compile(r'F[0-9]{3,}')
PROJECT_NAME = re.compile(r'[A-Za-z0-9一-鿿][ A-Za-z0-9_一-鿿-]{0,70}')
ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError)


def optional_bytes(root, relative):
    try:
        return regular_file(root, relative).read_bytes()
    except FileNotFoundError:
        return None


def object_from(raw):
    value = json.loads(raw, object_pairs_hook=project.unique)
    if not isinstance(value, dict):
        raise ValueError('需要 JSON 对象')
    return value


def comparison_rows(raw):
    headers = [cell.strip() for cell in comparison.HEADER.strip('|').split('|')]
    rows = []
    in_table = False
    for line in raw.decode('utf8').splitlines():
        line = line.strip()
        if not line.startswith('|'):
            in_table = False
            continue
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if cells == headers:
            in_table = True
            continue
        if not in_table or not FEATURE_ID.fullmatch(cells[0]):
            continue
        if len(cells) != len(headers) or not cells[1] or cells[3] not in comparison.STATES:
            raise ValueError('功能对比表的正式功能行缺少信息')
        rows.append((cells[0], {'名称': cells[1], '对比表状态': cells[3]}))
    return project.unique(rows)


def feature_index(directory):
    raw = optional_bytes(directory, project.DATA)
    if raw is not None:
        return project.DATA, raw, project.parse(raw.decode('utf8'))
    raw = optional_bytes(directory, comparison.NAME)
    if raw is None:
        raise FileNotFoundError('功能清单和功能对比表均缺失')
    return comparison.NAME, raw, comparison_rows(raw)


def stopped(root, directory, name):
    holds = optional_bytes(root, stage.BOARD_HOLDS)
    if holds is not None and stage.paused(name, stage.paused_projects(holds)):
        return True
    note = optional_bytes(directory, intake.NOTE)
    local = {}
    if note is not None:
        # A reference to the board's filename is not an instruction to pause.
        local[intake.NOTE] = note.decode('utf8').replace('`' + stage.BOARD_HOLDS + '`', '[工作台暂停清单]')
    if scoped_path(directory, stage.HOLD).exists():
        local[stage.HOLD] = ''
    return stage.held(local) or bool(intake.withdrawal(local))


def read_declarations(directory, warnings):
    try:
        raw = optional_bytes(directory, verified.card(2))
        if raw is None:
            return {}
        rows = object_from(raw)['功能']
        if not isinstance(rows, dict) or any(not isinstance(row, dict) for row in rows.values()):
            raise ValueError('第二卡功能格式错误')
        return rows
    except ERRORS:
        warnings.append('第二卡功能声明无法读取')
        return {}


def active_catalog(root, warnings):
    try:
        raw = optional_bytes(root, resources.INDEX.as_posix())
        catalog = object_from(raw) if raw is not None else {}
        if raw is None:
            warnings.append('可复用资产目录缺失')
    except ERRORS:
        warnings.append('可复用资产目录无法读取')
        return {}
    active = {}
    for key, entry in catalog.items():
        if not re.fullmatch(r'[MT][0-9]{3,}', key):
            warnings.append('可复用资产目录含无效编号')
            continue
        try:
            if resources.verified_asset(root, key, entry):
                active[key] = entry
        except ERRORS:
            warnings.append(f'{key} 的目录记录或版本依据待核')
    return active


def review_rows(root, name, index, features, warnings, public_only):
    paths = [f'{PUBLIC_REVIEWS}/{name}.json']
    if not public_only:
        paths.insert(0, f'{REVIEWS}/{name}.json')
    path = None
    try:
        for candidate in paths:
            path = candidate
            raw = optional_bytes(root, path)
            if raw is not None:
                break
        else:
            return None, {}
        record = object_from(raw)
        if (record.get('schema_version') != 1 or record.get('project') != name
                or record.get('feature_index') != index or not isinstance(record.get('features'), dict)):
            raise ValueError('项目或功能清单版本不符')
        decisions = record['features']
        if decisions.keys() - features.keys():
            warnings.append('资产复核记录含未登记的功能编号')
        return path, decisions
    except ERRORS:
        warnings.append('项目资产复核记录不可读、目标不符或功能清单已变更')
        return path, {}


def declaration(row, card):
    for source, detail in ((verified.card(2), card), (project.DATA, row)):
        asset = detail.get('模板', '')
        version = detail.get('模板版本', '')
        if isinstance(asset, str) and asset.strip():
            return {'asset': asset, 'version': version if isinstance(version, str) else '', 'source': source}
    return None


def public_reference(reference):
    parts = reference['path'].split('/')
    if any(part.casefold() in PRIVATE_PARTS or part.casefold().startswith('.env') for part in parts):
        raise ValueError('公开索引不能使用本机或私有依据')


def reviewed_decision(directory, decision, catalog, public):
    state = decision['decision']
    if state not in ('project_only', 'candidate', 'recorded_adoption', 'unverified'):
        raise ValueError('未知复用判断')
    reason = stage.filled(decision['reason'], '复用判断理由')
    if public:
        public_reference(decision['source'])
        public_reference(decision['evidence'])
    source = check_reference(directory, decision['source'])
    proof = check_reference(directory, decision['evidence'])
    if source['path'] == proof['path'] or source['sha256'] == proof['sha256']:
        raise ValueError('源码与核对依据须可分别查回')
    result = dict(decision=state, reason=reason, source=source, evidence=proof)
    if state == 'recorded_adoption':
        key, version = decision['asset'], decision['version']
        if key not in catalog or version != catalog[key]['版本']:
            raise ValueError('采用的资产或版本待核')
        use = decision['use']
        if use not in ('copy', 'reference'):
            raise ValueError('采用方式无效')
        if use == 'copy' and source['sha256'] != catalog[key]['源码摘要']:
            raise ValueError('复制件与资产固定版本不符')
        result.update(asset=key, version=version, use=use)
    return result


def inspect_project(root: Path, name: str, *, public_only: bool = False) -> dict:
    """Return schema version 1, scoped to one explicit project and its local records."""
    result = dict(schema_version=1, project=name, status='unavailable', feature_index=None,
                  review_source=None, features={}, candidates={}, warnings=[], counts={})
    warnings = result['warnings']
    if not isinstance(name, str):
        raise TypeError('name 必须为项目名称字符串')
    if not PROJECT_NAME.fullmatch(name) or name != name.strip():
        warnings.append('项目名称无效')
        return result

    root = Path(root).absolute()
    try:
        project.check_new_name(name)
        directory = scoped_path(root, f'{project.BASE}/{name}')
        if not directory.is_dir():
            result['status'] = 'missing'
            warnings.append('未找到指定项目目录')
            return result
        if stopped(root, directory, name):
            result['status'] = 'held'
            warnings.append('检测到暂停或停撤提示，待核原件')
            return result
        path, raw, rows = feature_index(directory)
        if not rows:
            raise ValueError('缺少可索引的正式功能')
    except ERRORS:
        warnings.append('项目路径、暂停记录或正式功能来源无法核实')
        return result

    index = result['feature_index'] = {'path': path, 'sha256': hashlib.sha256(raw).hexdigest()}
    cards = read_declarations(directory, warnings)
    catalog = active_catalog(root, warnings)
    review_source, decisions = review_rows(root, name, index, rows, warnings, public_only)
    result['review_source'] = review_source
    public = bool(review_source and review_source.startswith(PUBLIC_REVIEWS + '/'))
    counts = dict(total=len(rows), unverified=0, project_only=0, candidate=0, recorded_adoption=0)
    for key, row in sorted(rows.items()):
        entry = {
            'name': row['名称'],
            'feature_source': path,
            'declared_method': row.get('方式'),
            'reported_acceptance': row.get('验收', row.get('对比表状态')),
            'declared_asset': declaration(row, cards.get(key, {})),
            'decision': 'unverified',
            'reason': '待核实现来源、复用判断和样例证据',
        }
        if key in decisions:
            try:
                entry.update(reviewed_decision(directory, decisions[key], catalog, public))
            except ERRORS:
                warnings.append(f'{key} 复用判断、文件依据或资产版本待核')
        if entry['decision'] == 'candidate':
            digest = entry['source']['sha256']
            group = result['candidates'].setdefault(digest, {
                'features': [],
                'registered_matches': sorted(k for k, value in catalog.items() if value['源码摘要'] == digest),
            })
            group['features'].append(key)
            entry['candidate_sha256'] = digest
        counts[entry['decision']] += 1
        result['features'][key] = entry
    result['counts'] = counts
    result['status'] = 'partial' if warnings or counts['unverified'] else 'ok'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('name')
    parser.add_argument('--public-only', action='store_true', help='忽略 03 的本机复核记录')
    args = parser.parse_args()
    result = inspect_project(args.root, args.name, public_only=args.public_only)
    print(json.dumps(result, ensure_ascii=True, indent=2))
