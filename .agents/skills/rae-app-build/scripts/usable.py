"""Check an explicitly scoped usable release without executing submitted code."""
import hashlib
import re

import stage
from delivery_scope import PRIVATE_NAMES
from intake import withdrawal
from stage import require
from sync import SECRET

RECORD = '00 项目管理/成品验收.json'
PROOF = '05 测试与验收/成品实测.json'
LABEL = '成品可用性验收'


def fingerprint(files):
    # Exclude both records to avoid circular hashes. Bind the proof separately.
    return stage.digest({k: v for k, v in files.items() if k not in (RECORD, PROOF)})


def validate(name, before, after, paused):
    require(not paused and not any(stage.held(f) or withdrawal(f) for f in (before, after)),
            '项目停撤待核')
    require(not before or RECORD in before, '不得替换已有验收链')
    require(RECORD in after and stage.STATE not in after, '不得移除成品记录或混入阶段链')
    for path, body in after.items():
        require(not PRIVATE_NAMES.search(path) and not path.startswith('00 项目管理/执行/')
                and all(not part.startswith('.') or part == '.gitignore' for part in path.split('/'))
                and not (isinstance(body, str) and ('\0' in body or SECRET.search(body))),
                '发现私件或敏感内容，须审阅')
    require({RECORD, PROOF} <= after.keys(), '缺少验收或实测记录')
    record = stage.read_json(after, RECORD)
    proof = stage.read_json(after, PROOF)
    require(record.keys() == {'项目', '类型', '入口', '实测摘要', '启动', '重开', '功能'}
            and proof.keys() == {'项目', '入口', '版本', '读数'}, '验收或实测字段不完整')
    readme = after.get('README.md', '')
    entry = record['入口']
    require(record['类型'] == LABEL and record['项目'] == name and LABEL in readme
            and '原版一致性未签收' in readme and '限制' in readme, '须明确项目、交付性质和限制')
    require(isinstance(entry, str) and entry.startswith('07 成品与交付/') and entry in readme
            and after.get(entry) and entry.strip() == entry, '缺少说明中列明的实际成品入口')
    require(proof['项目'] == name and proof['入口'] == entry and proof['版本'] == fingerprint(after)
            and record['实测摘要'] == hashlib.sha256(after[PROOF].encode()).hexdigest(),
            '成品版本、入口或实测记录已变化')
    scope = record['功能']
    require(isinstance(scope, dict) and scope and all(re.fullmatch(r'F[0-9]+', k) for k in scope),
            '须逐项列出约定功能')
    if before:
        require(stage.read_json(before, RECORD)['功能'].keys() <= scope.keys(), '不能漏掉已交付功能')
    planned = {**scope, '启动': record['启动'], '重开': record['重开']}
    results = proof['读数']
    require(isinstance(results, dict) and results.keys() == planned.keys(), '实测未覆盖交付范围')
    for key, expected in planned.items():
        row = results[key]
        require(isinstance(expected, str) and expected.strip() and isinstance(row, dict)
                and isinstance(row.get('操作'), str) and row['操作'].strip()
                and row.get('实得') == expected and type(row.get('退出码')) is int
                and row['退出码'] == 0 and isinstance(row.get('原件摘要'), str)
                and re.fullmatch('[0-9a-f]{64}', row['原件摘要']),
                '缺实测或结果不符 '+key)
    return LABEL + ' · 仅核记录与交付内容，原版一致性未签收'


def check_originals(name, before, after, paused, directory):
    """Local cross-check only. The controller supplies the trusted proof directory."""
    from verified_return import identity, read_pinned
    validate(name, before, after, paused)
    rows = stage.read_json(after, PROOF)['读数']
    stage.safe(directory)
    require(directory.is_absolute() and directory.resolve() == directory, '请指定独立原件目录的实际绝对路径')
    pin = identity(directory, folder=True)
    expected = {key + '.bin' for key in rows}
    require({p.name for p in directory.iterdir()} == expected, '原件与本次验收范围不一致')
    pins = {}
    for key, row in rows.items():
        proof = directory / (key + '.bin')
        raw, pins[proof] = read_pinned(proof)
        require(raw and hashlib.sha256(raw).hexdigest() == row['原件摘要'], '原件为空或摘要不符 '+key)
    require(all(identity(p) == stamp for p, stamp in pins.items())
            and identity(directory, folder=True) == pin, '核对期间原件已变')
    return dict(版本=fingerprint(after), 逐件摘要相符=list(rows))
