"""Reader-facing scope at delivery. Never infer acceptance from the table."""
import re
from urllib.parse import quote

NAME = '原版与复刻版功能对比表.md'
LINK = f'[原版与复刻版功能对比表]({NAME})'
HEADER = '|编号|原版功能或范围|复刻版实际效果|状态|差异与限制|验证依据|'
STATES = ('已实现', '部分实现', '替代实现', '未实现', '待核', '范围外')


def template(ids):
    rows = [f'|{key}|待填写|待填写|待核|待填写|待填写|' for key in sorted(ids)]
    return '\n'.join(['# 原版与复刻版功能对比表', '', '## 总览', '待填写版本、模块、已实现数与正式功能总数。草案和技能另列。',
                      '', '## 正式功能', HEADER, '|---|---|---|---|---|---|', *rows,
                      '', '## 使用限制与后续', '待填写替代方案、扩展、未核项和下一步。', ''])


def validate(files, features, extra=()):
    from stage import require
    text = files.get(NAME, '')
    readme = files.get('README.md', '')
    require(any(']('+p+')' in readme for p in (NAME, quote(NAME), './'+NAME, './'+quote(NAME))),
            'README 须链接 '+NAME)
    require(isinstance(text, str) and HEADER in text and '待填写' not in text, '缺少完整对比表 '+NAME)
    rows = {}
    for line in text.splitlines():
        if not re.match(r'^\|\s*[FRS]\d+\s*\|', line):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        key = cells[0]
        require(len(cells) == 6 and all(c and c not in ('-', '—', 'TODO') for c in cells)
                and cells[3] in STATES, '对比表缺列或状态无效 '+key)
        require(key not in rows, '对比表重复 '+key)
        rows[key] = cells[3]
    actual = {k for k in rows if k.startswith('F')}
    require(actual == set(features) and actual, '正式功能编号不符 '+str(sorted(actual ^ set(features))))
    require(set(extra) <= rows.keys(), '草案或技能漏项 '+str(sorted(set(extra)-rows.keys())))
    count = sum(rows[k] == '已实现' for k in actual)
    require(re.search(rf'已实现 {count}/{len(actual)}(?![0-9])', text), '请核对总览中的已实现数与正式功能总数')
    return count, len(actual)
