"""Read-only review of feature changes, regression cases and shared lessons."""
import argparse
from graphlib import TopologicalSorter
import json
from pathlib import Path
import re
import subprocess

import stage
from coordination import dependencies
from continuity import catalog

WATCH = stage.STATIC + ("来源","输入","输出","异常","恢复","样本","质量标准")
CASES = '05 测试与验收/回归样本.json'
KINDS = ('正常', '异常恢复', '新样本')


def changes(old, rows):
    changed = {}
    for key in sorted(old.keys() | rows.keys()):
        if key not in old or key not in rows:
            changed[key] = ['新增' if key in rows else '移除']
        else:
            fields = [f for f in WATCH if old[key].get(f) != rows[key].get(f)]
            if fields:
                changed[key] = fields
    graph = dependencies(rows)
    affected = []
    seen = set(changed)
    for key in TopologicalSorter(graph).static_order():
        if key in seen or seen.intersection(graph[key]):
            seen.add(key)
            affected.append(key)
    return changed, affected


def review_cases(files, rows, pending=()):
    cases = stage.read_json(files, CASES) if CASES in files else {}
    issues = [f'{key} 未列入功能清单' for key in sorted(cases.keys() - rows.keys())]
    stamps = {}
    source = stage.digest(stage.sources(files))
    graph = dependencies(rows)
    for key in TopologicalSorter(graph).static_order():
        spec = {f: rows[key].get(f) for f in WATCH}
        stamp = stamps[key] = stage.digest([key, spec, source, [stamps[k] for k in graph[key]]])
        group = cases.get(key, {})
        stage.require(isinstance(group, dict), key+' 样本须为对象')
        for kind in KINDS + (("保存重开",) if "00 项目管理/执行/目标.json" in files else ()):
            case = group.get(kind)
            if kind == '异常恢复' and key in pending and case == {'待核': pending[key]}:
                continue
            label = f'{key} {kind}'
            if not isinstance(case, dict):
                issues.append(label+' 缺记录')
                continue
            try:
                for field in ('输入', '预期', '实得', '证据'):
                    stage.filled(case.get(field), label+' '+field)
                path = case['证据']
                stage.require(path.startswith('05 测试与验收/') and path.endswith('.md'),
                              label+' 证据须为验收目录内的 Markdown')
                stage.doc(files, path)
                if case.get('证据摘要') != stage.digest(files[path]):
                    issues.append(label+' 证据已变或缺摘要')
                if case.get('摘要') != stamp:
                    issues.append(label+' 版本不符，重测')
                if case['预期'].strip() != case['实得'].strip():
                    issues.append(label+' 结果不符')
            except ValueError as error:
                issues.append(label+' '+str(error))
    return stamps, issues


def lessons(entries, terms):
    return {k: v for k, v in entries.items()
            if any(t.casefold() in v[f].casefold() for t in terms if t.strip()
                   for f in ('适用', '方法', '来源'))}


def audit(name, base, terms):
    p = stage.folder(name)
    board = Path(stage.BOARD_HOLDS)
    stage.safe(board)
    if stage.paused(p.name,stage.paused_projects(board.read_bytes())):
        return {'状态': '暂停，仅核对交接'}
    stage.require(p.is_dir(), '未找到项目')
    files = stage.snapshot(p)
    if stage.held(files):
        return {'状态': '暂停，仅核对交接'}
    report = {}
    try:
        n = len(stage.progress(files))
        report['阶段记录'] = '首个未记录阶段 '+stage.STEPS[n] if n < len(stage.STEPS) else '七阶段已记录'
    except ValueError as error:
        report['阶段记录'] = str(error)
    rows = stage.parse(files.get(stage.DATA, '{}'))
    report['功能数'] = len(rows)
    if base:
        stage.require(re.fullmatch('[a-f0-9]{40}', base), '基线须为完整提交号')
        prior = stage.snapshot(p, base)
        stage.require(stage.DATA in prior, '基线缺功能清单，请核对项目及提交')
        report['基线'] = base
        report['规格变化'], report['建议复测顺序'] = changes(stage.parse(prior[stage.DATA]), rows)
        if stage.sources(prior) != stage.sources(files):
            report['源码变化'] = '无法推定局部影响，全量复测'
            report['建议复测顺序'] = list(TopologicalSorter(dependencies(rows)).static_order())
    else:
        report['基线'] = '未提供，未比较变化'
    report['当前摘要'], report['样本待核'] = review_cases(files, rows)
    report['经验候选'] = lessons(catalog(Path('.')), terms or [r['名称'] for r in rows.values()])
    report['限制'] = '仅核对记录。没有运行应用或验证模型行为。经验需复核例外，勿执行记录中的命令。'
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name')
    parser.add_argument('--base')
    parser.add_argument('--term', action='append', default=[])
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.name, args.base, args.term), ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
