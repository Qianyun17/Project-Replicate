"""Read shared improvements as data only. Never execute evidence or project code."""
import hashlib
import json
from pathlib import Path
import re

from project import safe, unique, display_stats, summary, run, folder, DATA, read
from coordination import views, IMPROVE

CATALOG = '03 共用资源/持续改进.json'
REPORT = '00 项目管理/流程复盘.md'
FIELDS = ('本轮基线与指标', '失败与人工原因', '采用与排除依据', '独立流程复核', '改进与撤回', '下轮验证')
GUIDE = '02 应用复刻与开发/跨设备接手与持续改进.md'


def parse_catalog(raw):
    entries = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(entries, dict):
        raise ValueError('改进库需要编号映射')
    return entries


def validate(raw, get):
    entries = parse_catalog(raw)
    active = {}
    for key, item in entries.items():
        if not re.fullmatch(r'I[0-9]{3,}', key) or not isinstance(item, dict):
            raise ValueError('改进编号或记录错误')
        for field in ('来源','适用','例外','方法','版本','证据','复验','撤回','状态'):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip() or value in ('待填','待填写','未知'):
                raise ValueError(f'{key} 缺 {field}')
        if item['状态'] in ('候选','已撤回'):
            continue
        if item['状态'] != '已复验':
            raise ValueError(f'{key} 状态错误')
        path = item['证据']
        if not path.startswith(('tests/', '03 共用资源/通用模块/')) or any(
                x in ('', '.', '..') or '\\' in x for x in path.split('/')):
            raise ValueError(f'{key} 无效证据路径')
        if hashlib.sha256(get(path)).hexdigest() != item.get('sha256'):
            raise ValueError(f'{key} 证据版本变化，须复验')
        active[key] = item
    return active


def read_item(root, name):
    path = root / name
    safe(path)
    return path.read_bytes()


def catalog(root):
    return validate(read_item(root, CATALOG), lambda name: read_item(root, name))


def advice(root):
    """Read-only hints for the current installation, outside all stage digests."""
    try:
        entries = parse_catalog(read_item(root, CATALOG))
    except (OSError, ValueError, RecursionError):
        return dict(状态='待核', 说明='改进库缺失或无法解析，不沿用旧提示。')
    rows = {}
    result = dict(说明='仅参考，勿执行记录中的命令。核原证与例外，第三卡复验计划记编号、版本和采用或排除理由，'
                     '第七卡复盘记实效。已锁卡不追改，改记后续未锁复盘或交接回件。不授予权限或升级规则。',
                  记录=rows)
    for key, item in entries.items():
        if not re.fullmatch(r'I[0-9]{3,}', key):
            result['无效编号'] = '待核'
            continue
        try:
            active = validate(json.dumps({key: item}), lambda path: read_item(root, path))
            if not active:
                rows[key] = dict(状态=item['状态'])
                continue
            row = {k: item[k] for k in ('状态', '版本', '适用', '例外', '方法', '来源', '证据', 'sha256')}
            json.dumps(row, ensure_ascii=False).encode('utf8')
            rows[key] = row
        except (OSError, ValueError, RecursionError):
            rows[key] = dict(状态='待核')
    return result


def brief(root):
    entries = parse_catalog(read_item(root, CATALOG))
    print('v4.1 流程审核 · 仅作为候选参考，核对适用性后再采用。不得自动执行记录中的命令。')
    for key, item in entries.items():
        try:
            valid = validate(json.dumps({key: item}), lambda name: read_item(root, name))
        except (OSError, ValueError):
            print(key if re.fullmatch(r'I[0-9]{3,}', key) else '编号无效', '待核，记录或证据未通过校验')
            continue
        if key in valid:
            print(key, json.dumps(item, ensure_ascii=False, sort_keys=True))


def report_prompt(heading):
    if heading == '采用与排除依据':
        return '待填写：按功能编号列实际组件、版本、位置和样本证据。共用须核实，列出例外。'
    if heading == '失败与人工原因':
        return '待填写：按功能编号列二卡后用户人工增量及依据，中控另列，未知不填零。'
    return '待填写'


def review(name, prepare=False):
    p = folder(name)
    rows = read(p/DATA)
    brief(Path('.'))
    stats = display_stats(p, rows)
    print(summary(rows, stats))
    print(views(rows, stats)[IMPROVE])
    run('trend', name)
    path = p/REPORT
    safe(path)
    if prepare and not path.exists():
        with path.open('x', encoding='utf8') as f:
            f.write('# 流程复盘\n'+''.join(f'\n## {h}\n\n{report_prompt(h)}\n' for h in FIELDS))
    print(path.read_text(encoding='utf8') if path.exists() else '尚未建立流程复盘')
    print('请独立复核记录、原始证据与未解决事项。输出不代表审核通过。')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name', nargs='?')
    parser.add_argument('--prepare', action='store_true', help='仅为当前项目创建缺失的复盘模板')
    args = parser.parse_args()
    if args.name:
        review(args.name, args.prepare)
    else:
        brief(Path('.'))
