"""Compile observed user outcomes into the existing register. No project writes."""
import json
import re
import subprocess
from graphlib import TopologicalSorter


from coordination import dependencies
from project import parse, safe, unique
from stage import digest, filled, require, sources

FIELDS = '名称 用途 操作 输入 实现 输出 异常 恢复 验法'.split()
VERBATIM = ('用途', '输入', '输出', '验法')
DESIGN = '选型 备选 取舍 许可 成本 失败后备 实现位置 测试位置'.split()
DIMENSIONS = '操作 输出 异常恢复 保存重开'.split()


def read_object(path):
    safe(path)
    obj = json.loads(path.read_text(encoding='utf8'), object_pairs_hook=unique)
    require(isinstance(obj, dict), '输入须为 JSON 对象')
    return obj


def compile_rows(inventory):
    rows = {}
    excluded = {}
    require(inventory, '先录入原版能力或直接需求')
    for key, item in inventory.items():
        require(re.fullmatch('F[0-9]{3,}', key) and isinstance(item, dict), key)
        filled(item.get('来源'), key+' 来源')
        if '排除依据' in item:
            excluded[key] = filled(item['排除依据'], key)
            continue
        row = {f: filled(item.get(f), key+' '+f) for f in FIELDS}
        # Validate with filled, but compare these fields exactly as observed.
        row.update({f: item[f] for f in VERBATIM})
        row.update(依赖=item.get('依赖','无'), 来源=item['来源'], 方式='待定', 开发='待开始',
                   验收='未验证', 人工='', 人工次数=None, 证据='', 负责人='主控', 模板='', 模板版本='')
        rows[key] = row
    require(rows, '无纳入范围的功能')
    parse(json.dumps(rows))
    order = list(TopologicalSorter(dependencies(rows)).static_order())
    return {'清单':rows, '排除待主控核实':excluded, '顺序':order,
            '单侧实测骨架':{k:{d:dict(样本='',结果='',证据='',版本='') for d in DIMENSIONS} for k in order},
            '方案骨架':{k:{field:'' for field in DESIGN} for k in order}}


def gaps(rows, inventory, design):
    issues = []
    for key in sorted(rows.keys() | inventory.keys() | design.keys()):
        observed = inventory.get(key, {})
        if not observed:
            issues.append(key+' 缺需求或原版来源')
        if observed.get('排除依据','').strip() and key not in rows:
            filled(observed['排除依据'], key)
            issues.append(key+' 人工核实排除依据')
            continue
        if key not in rows:
            issues.append(key+' 遗漏功能')
            continue
        for obj, fields in ((observed,['来源']), (rows[key],FIELDS), (design.get(key,{}),DESIGN)):
            for field in fields:
                try:
                    filled(obj.get(field),key+' '+field)
                except ValueError as exc:
                    issues.append(str(exc))
        if rows[key]['方式']=='待定':
            issues.append(key+' 未选实现方式')
        if design.get(key,{}).get('选型') == design.get(key,{}).get('备选'):
            issues.append(key+' 缺不同的备选方案')
    for k in rows.keys() & inventory.keys():
        if inventory[k].get('排除依据'):
            issues.append(k+' 同时纳入和排除')
        for f in VERBATIM:
            if rows[k].get(f)!=inventory[k].get(f) and not design.get(k,{}).get('变更依据','').strip():
                issues.append(k+' '+f+' 已偏离原始目标，补变更依据')
    return issues or ([] if rows else ['空清单'])


def compare(files, rows, inventory, observed, actual):
    # Keep the original inventory independent of the implementation register.
    require(inventory and rows,'空清单不可对照')
    stamp = digest([sources(files),{k:{f:r.get(f) for f in FIELDS+['依赖','模板版本']} for k,r in rows.items()}])
    tasks = {}
    for key in sorted(rows.keys() | inventory.keys() | observed.keys() | actual.keys()):
        if key not in rows:
            tasks[key] = '核实排除依据' if inventory.get(key,{}).get('排除依据') else '遗漏功能，回到产品理解'
            continue
        if key not in inventory:
            tasks[key] = '补需求来源'
            continue
        ref, out = observed.get(key,{}), actual.get(key,{})
        result = {}
        for field in DIMENSIONS:
            a, b = ref.get(field,{}), out.get(field,{})
            try:
                for sample in (a,b):
                    for f in ('样本','结果','证据','版本'):
                        filled(sample.get(f), key+' '+field+' '+f)
                if a['版本'] != inventory[key].get('原版版本'):
                    result[field] = '原版版本缺失或已变，重测'
                elif b['版本'] != stamp:
                    result[field] = '本方版本改变，重测'
                elif a['样本'] != b['样本']:
                    result[field] = '样本不同，重测'
                elif a['结果'] != b['结果']:
                    result[field] = '修复差异并重跑原样本'
                else:
                    result[field] = '记录一致，须复核证据'
            except ValueError:
                result[field] = '未验证，补采同一样本'
        tasks[key] = result
    return {'本方版本':stamp, '逐项对照':tasks, '待办':[k for k,v in tasks.items()
            if isinstance(v,str) or any(not x.startswith('记录一致') for x in v.values())]}


def search(query):
    # Only the caller's public keywords go to GitHub. No package installs.
    require(query.strip() and not query.startswith('-'), '请给出公开技术关键词')
    data = subprocess.check_output(['gh','search','repos',query,'--archived=false',
        '--limit','15','--sort','stars','--json','fullName,url,license,updatedAt,description'],
        text=True,timeout=30)
    return {'仅候选，核对依赖、商用许可和运行费用后选用':[
        x for x in json.loads(data) if (x.get('license') or {}).get('key')
        in ('apache-2.0','mit','isc','bsd-2-clause','bsd-3-clause','mpl-2.0')]}


def plan_text(rows, design):
    order = list(TopologicalSorter(dependencies(rows)).static_order())
    lines = ['# 逐功能方案草案','', '按依赖先后实施，合入技术方案后再进行同版评审。']
    for k in order:
        lines += ['',f"## {k} {rows[k]['名称']}",f"操作与结果 · {rows[k]['操作']} → {rows[k].get('输出','待填写')}",
                  f"依赖 · {rows[k]['依赖']}"]
        lines += [f"- {f} · {design.get(k,{}).get(f) or '待填写'}" for f in DESIGN]
        lines += [f"- 验收 · {rows[k]['验法']}"]
    return '\n'.join(lines)
