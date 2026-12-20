"""Start an explicitly requested project or collect local test evidence."""
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import datetime, timezone

import stage
from project import BASE, DATA, folder, read, run, safe

NEXT = (
    '核对用户目标、授权与旧版本，补全接手核对.md',
    '把目标拆为独立用户结果，填功能清单、范围、原版核对与三类样本',
    '查经验与现有模块，编写方案，运行 stage.py review 并记录实际评审和裁决',
    '在隔离环境验证关键风险，保存实测输入、输出和备用路线',
    '按依赖实现本方功能，补失败复现测试和联调，复修后重跑',
    '独立复测新样本、异常恢复、重开和导出，核实逐项证据',
    '核对启动、备份和维护，独立复核后填写复盘与交接',
    '旧版记录未认证，先核对原版差异、回归样本并按 6.0 复验',
)
LOG = Path('.local/replication')


def create(name, goal):
    p = folder(name)
    code = name.split()[0]
    stage.require(re.fullmatch(r'P[0-9]{3,} .+', name), '使用 project.py next 返回的编号，加空格和本方名称')
    stage.require(goal.strip() and '\n' not in goal and '\r' not in goal, '请给一行可共享的目标摘要')
    holds = stage.paused_projects(Path(stage.BOARD_HOLDS).read_bytes())
    stage.require(not stage.paused(name,holds), '项目已暂停')
    for other in Path(BASE).glob('P*'):
        parts = other.name.split(maxsplit=1)
        if parts[0] == code or parts[1:] == [name.split(maxsplit=1)[1]]:
            raise ValueError('已有项目，请只读核对后接手：'+other.name)
    stage.require(not p.exists(), '已有目录，保留现场')
    with redirect_stdout(io.StringIO()):
        run('init', name)
    note = p/'00 项目管理/接手核对.md'
    safe(note)
    with note.open('x', encoding='utf8') as out:
        out.write(f'# {name}\n\n## 目标与授权\n{goal.strip()}\n待填写授权边界\n'
                  '\n## 原始资料链接\n待填写\n\n## 已有成果与基线\n待填写\n\n## 暂停与范围核对\n待填写\n')


def guidance(files):
    import verified
    if verified.is_current(files):
        import intake
        result=intake.display(files, verified.verdict(files))
        return result['有效阶段'], result['状态']+' · '+result['下一步']
    records = stage.read_json(files, stage.STATE)['完成'] if stage.STATE in files else []
    stage.require(isinstance(records, list) and len(records)<=7, '阶段记录无效')
    for n in range(1,len(records)+1):
        try:
            stage.progress({**files,stage.STATE:json.dumps({'完成':records[:n]})})
        except (ValueError, KeyError, TypeError) as error:
            return n-1, f'第 {n} 阶段需重核，保留原件并按退回流程处理。{error}'
    return len(records), NEXT[len(records)]


def receipt(name):
    path = LOG/(name+'.jsonl')
    safe(path)
    return path


def latest(name, files):
    path = receipt(name)
    if not path.is_file():
        return '未运行本机回归'
    item = json.loads(path.read_text(encoding='utf8').splitlines()[-1])
    if item['版本'] != version(files):
        return '代码、测试或规格已改变，旧结果不可沿用'
    return item


def version(files):
    return stage.digest({k:v for k,v in files.items() if k.startswith((stage.CODE,'05 测试与验收/')) or k==DATA})


def regression(name):
    p = folder(name)
    stage.require(not stage.paused(name,stage.paused_projects(Path(stage.BOARD_HOLDS).read_bytes())), '暂停中')
    files = stage.snapshot(p)
    stage.require(not stage.held(files) and guidance(files)[0]>=4,'暂停或尚未通过技术验证')
    tests = p/'05 测试与验收'
    stage.require(any(tests.glob('test_*.py')), '无 test_*.py，未执行，请先补复现测试')
    path = receipt(name)
    path.parent.mkdir(parents=True,exist_ok=True)
    cmd = [sys.executable,'-B','-X','utf8','-m','unittest','discover','-s',tests.name,'-v']
    env = dict(os.environ,PYTHONPATH=str((p/stage.CODE).resolve()))
    try:
        result = subprocess.run(cmd,cwd=p,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                timeout=180,encoding='utf8',errors='replace')
        print(result.stdout,file=sys.stderr)
        count = re.search(r'^Ran (\d+) tests? in ',result.stdout,re.M)
        total = int(count[1]) if count else 0
        ok = result.returncode==0 and total and result.stdout.rstrip().endswith('\nOK')
        state = '测试通过' if ok else '未通过或有跳过，检查失败输出并复现'
    except subprocess.TimeoutExpired:
        total, state = 0,'超时，请检查进程及已产生的副作用'
    if version(stage.snapshot(p)) != version(files):
        state = '测试期间文件变化，请核对后重测'
    item = {'时间':datetime.now(timezone.utc).isoformat(),'版本':version(files),'测试数':total,'结果':state}
    with path.open('a',encoding='utf8') as out:
        out.write(json.dumps(item,ensure_ascii=False)+'\n')
    checks = LOG/(name+'.checks.jsonl')
    safe(checks)
    case_id = stage.digest({k:v for k,v in files.items()
                            if k.startswith('05 测试与验收/') and Path(k).name.startswith('test_') and k.endswith('.py')})
    event = {**item,'类型':'python','输入':case_id,'结果':'通过' if state=='测试通过' else '未通过'}
    with checks.open('a',encoding='utf8') as out:
        out.write(json.dumps(event,ensure_ascii=False)+'\n')
    return item
