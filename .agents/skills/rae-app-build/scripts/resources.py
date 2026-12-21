"""Versioned resources, ownership and review routing. No external dispatch."""
import hashlib
import re
from pathlib import Path
from graphlib import TopologicalSorter

from coordination import dependencies
from project import safe
from stage import filled, require, digest, proposal, reviews, REVIEW
from specification import read_object
import json

INDEX=Path('03 共用资源/可复用资产.json')


def fingerprint(path):
    safe(path)
    require(path.is_file(),'缺资源 '+str(path))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verified_asset(root,k,item):
    require(re.fullmatch(r'[MT]\d{3,}',k) and item['类型'] in ('模块','模板'),k)
    require(item['状态'] in ('候选','已验证','跨项目复用','已停用'), '未知状态')
    if item['状态'] in ('候选','已停用'):
        return False
    for f in ('名称','版本','适用','例外','接口','许可','依赖','复验','升级回退','来源'):
        filled(item.get(f),k+' '+f)
    for field in ('源码','测试'):
        path = Path(item[field])
        require(not path.is_absolute() and '..' not in path.parts and
                path.parts[0] in ('03 共用资源','tests','.agents'),k+' 路径错误')
        require(fingerprint(root / path)==item[field+'摘要'], k+' 内容变更，先复验')
    return True


def resources(terms):
    entries = read_object(INDEX)
    result = {}
    for k,item in entries.items():
        if not verified_asset(Path("."),k,item):
            continue
        if not terms or any(t.casefold() in (item['名称']+item['适用']).casefold() for t in terms):
            result[k]=item
    return result


def route(files,rows,config):
    workers = config.get('可用执行者',[])
    require(isinstance(workers,list) and all(isinstance(x,str) and x.strip() for x in workers),'执行者格式错误')
    # A single checkout always has one writer.
    workers=list(dict.fromkeys(workers)) or ['主控']
    from replicate import guidance
    n,tip=guidance(files)
    if n!=4 and n!=5 or '需重核' in tip:
        return {'任务':{},'提示':tip}
    graph=dependencies(rows)
    tasks={}
    used=set()
    for k in TopologicalSorter(graph).static_order():
        r=rows[k]
        waiting=[d for d in graph[k] if tasks[d]['状态'] not in ('已验收','已联调')]
        owner='主控'
        if waiting:
            state='等待依赖'
        elif r['人工'].strip() or r['开发']=='阻塞':
            state='待解除阻塞'
        elif r['验收']=='未通过':
            state='返工'
        elif n==4 and r['开发']=='完成':
            evidence=config.get('联调',{}).get(k)
            state='已联调' if evidence and evidence.startswith('03 功能开发/') and evidence in files and files[evidence].strip() and '待填写' not in files[evidence] else '待核联调'
        elif r['验收']=='通过':
            state='已验收'
        else:
            available=next((w for w in workers if w not in used),None)
            if available:
                state='待派发开发' if n==4 else '待派发复验'
                owner=available
                used.add(owner)
            else:
                state='排队'
        tasks[k]={'状态':state,'等待':waiting,'建议负责人':owner,'验法':r['验法'],
                  '任务':r['名称'],'写入':'主控统一集成，其他人只读交回建议及证据'}
    return {'输入摘要':digest(rows),'任务':tasks,'提示':'建议分配，实际调用及回执由当前主控核实。阶段限制优先。'}


def quorum(files,rows,config):
    stamp=proposal(files,rows)
    available={}
    for item in config.get('连接',[]):
        for key in ('厂商','模型','连接依据'):
            filled(item.get(key),key)
        key=item['厂商'].strip().casefold()
        aliases={'codex':'openai','chatgpt':'openai','claude':'anthropic','gemini':'google','grok':'xai'}
        available[aliases.get(key,key)] = item['模型']
    mode=config.get('审核方式','当前AI')
    require(mode in ('多厂商','当前AI'),'未知审核方式')
    require(mode!='多厂商' or len(available)>=2,'选择多厂商须明确两家不同厂商')
    result={'方案摘要':stamp,'方式':mode,
            '任务包':[{'厂商':k,'模型':v,'输入摘要':stamp,'回交':'发现、依据、建议和真实回执'}
                  for k,v in available.items()] if mode=='多厂商' else [],
            '调用状态':'仅准备。默认独立 Codex 复核，其他厂商可选。主控核原件、分歧并裁决。'}
    if '裁决' in config:
        reviews({**files,REVIEW:json.dumps(config['裁决'])},rows)
        result['核对']='同版格式通过，仍需对照原始回执'
    return result
