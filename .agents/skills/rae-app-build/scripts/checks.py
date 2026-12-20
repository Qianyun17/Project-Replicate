"""Explicit local checks for reviewed code, with append-only diagnostic records."""
import importlib.util
import json
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit

import preflight
from project import safe
from stage import CODE, require, filled, digest
from replicate import LOG, version
from specification import read_object


def environment(files):
    needs = {preflight.PYTHON_REQUIRED:preflight.python_ready(), 'Git':bool(shutil.which('git'))}
    if CODE+'package.json' in files:
        needs.update({x:bool(shutil.which(x)) for x in ['node','npm']})
    if any(f.endswith('.html') for f in files) or CODE+'package.json' in files:
        needs['Playwright（可选界面验收）'] = importlib.util.find_spec('playwright') is not None
    steps = {'Git':'安装 Git 或仅使用解压副本，无法核对历史时注明',
             'node':'按锁文件核对项目支持的 Node LTS 版本，获准后安装',
             'npm':'核实项目使用的包管理器，先审查安装脚本和锁文件',
             preflight.PYTHON_REQUIRED:'先核实已有 Python 3.11 或更高版本，缺少时按本机系统补齐后重查',
             'Playwright（可选界面验收）':'在隔离环境安装 playwright，已有 Chrome 可用 chrome 通道'}
    return {'系统':platform.system(),'工具':needs,'引导':[steps[k] for k,v in needs.items() if not v],
            '依赖文件':[k for k in files if k.endswith(('requirements.txt','pyproject.toml','package.json','lock.json','yarn.lock','pnpm-lock.yaml'))],
            '下一步':'当前 AI 审查锁文件与现有环境，仅在需要本人登录、系统授权或额外费用时询问，配置后重新检查并运行项目测试。'}


def node_tests(p):
    tests = sorted(f for f in (p/'05 测试与验收').rglob('*') if f.suffix in ('.js','.mjs','.cjs') and '.test.' in f.name)
    require(tests,'没有 *.test.js、*.test.mjs 或 *.test.cjs')
    proc = subprocess.run(['node','--test','--test-reporter=tap',*map(str,tests)],
                          capture_output=True, text=True, timeout=180)
    print(proc.stdout[-2400:],proc.stderr[-1200:],file=sys.stderr)
    names = re.findall(r'^# Subtest: (.+)$',proc.stdout,re.M)
    require(names and not any(n.endswith(('.test.js','.test.mjs','.test.cjs')) for n in names),
            '只有文件级记录，缺具名测试')
    counts = dict(re.findall(r'^# (tests|pass|fail|skipped|todo) (\d+)', proc.stdout, re.M))
    require(proc.returncode==0 and int(counts.get('tests',0))>0 and counts.get('pass')==counts['tests']
            and all(counts.get(k)=='0' for k in ('fail','skipped','todo')), 'Node 测试失败、跳过或无有效测试')
    return int(counts['tests'])


def sql_tests(config):
    cases = config['断言']
    require(cases,'至少一条数据库断言')
    with sqlite3.connect(':memory:') as conn:
        def authorize(op,*_):
            blocked=(sqlite3.SQLITE_ATTACH,sqlite3.SQLITE_DETACH,sqlite3.SQLITE_PRAGMA)
            return sqlite3.SQLITE_DENY if op in blocked else sqlite3.SQLITE_OK
        conn.set_authorizer(authorize)
        conn.executescript(config['合成数据'])
        conn.set_authorizer(None)
        conn.execute('PRAGMA query_only=ON')
        conn.set_authorizer(authorize)
        for case in cases:
            rows = [list(row) for row in conn.execute(case['查询'])]
            require(rows==case['预期'],'数据库断言不符 '+case['查询'][:100])
    return len(cases)


def browser(config):
    url = urlsplit(config['地址'])
    require(url.scheme=='http' and url.hostname in ('localhost','127.0.0.1') and url.port
            and not url.username and not url.password,'仅允许本机带端口的 HTTP 测试地址')
    from playwright.sync_api import sync_playwright
    count = 0
    with sync_playwright() as pw:
        engine = pw.chromium.launch(headless=True, channel=config.get('通道', 'chrome'))
        ctx = engine.new_context(service_workers='block')
        ctx.route('**/*',lambda route: route.continue_() if urlsplit(route.request.url).netloc==url.netloc
                  and urlsplit(route.request.url).scheme=='http' else route.abort())
        page = ctx.new_page()
        page.set_default_timeout(6000)
        response = page.goto(config['地址'])
        require(response and response.ok,'无法加载测试页面')
        for step in config['步骤']:
            target = page.locator(step['选择器'])
            action, value = step['动作'], step.get('值','')
            if action=='填写':
                target.fill(value)
            elif action=='点击':
                target.click()
            elif action=='上传':
                target.set_input_files({'name':'fixture.csv','mimeType':'text/csv','buffer':value.encode()})
            elif action=='下载':
                with page.expect_download() as download:
                    target.click()
                require(download.value.path().read_text(encoding='utf-8-sig')==value,'下载结果不同')
                count+=1
            elif action=='文本':
                from playwright.sync_api import expect
                expect(target).to_be_visible()
                expect(target).to_have_text(value)
                count+=1
            else:
                raise ValueError('不支持的浏览器动作')
        engine.close()
    require(count,'缺界面断言')
    return count


def execute(kind,p,files,path=None):
    import stage
    from replicate import guidance
    require(guidance(files)[0]>=4, '先完成技术验证')
    config = read_object(path) if path else {}
    label = digest(config) if path else digest({k:v for k,v in files.items()
                if k.startswith('05 测试与验收/') and '.test.' in k})
    if kind=='node':
        require(path is None,'Node 自动发现测试')
    else:
        require(path is not None,'缺少已审阅的检查配置')
    log = LOG/(p.name+'.checks.jsonl')
    safe(log)
    log.parent.mkdir(parents=True,exist_ok=True)
    record = dict(类型=kind,输入=label,版本=version(files),时间=datetime.now(timezone.utc).isoformat())
    try:
        count = node_tests(p) if kind=='node' else {'sql':sql_tests,'ui':browser}[kind](config)
        require(version(stage.snapshot(p))==record['版本'],'检查期间版本变化')
        record.update(结果='通过',断言数=count)
    except Exception as exc:
        record.update(结果='未通过',错误类型=type(exc).__name__,处理='主控复现并修复，同一配置重测，再跑受影响功能')
        print(str(exc)[:1200],file=sys.stderr)
    with log.open('a',encoding='utf8') as out:
        out.write(json.dumps(record,ensure_ascii=False)+'\n')
    return record


def candidate(p,details):
    log=LOG/(p.name+'.checks.jsonl')
    safe(log)
    events=[json.loads(line) for line in log.read_text(encoding='utf8').splitlines()]
    import stage
    require(events,'无复测记录')
    if details.get('类型'):
        events=[e for e in events if e['类型']==details['类型']]
    require(events,'未找到该类型的回执')
    latest=events[-1]
    require(latest['版本']==version(stage.snapshot(p)),'复测后版本改变，先重跑')
    require(latest['结果']=='通过','先完成失败用例复测')
    prior=next((e for e in reversed(events[:-1]) if e['结果']=='未通过' and
                (e['类型'],e['输入'])==(latest['类型'],latest['输入'])),None)
    require(prior,'缺少同输入失败记录')
    for f in ('适用','例外','方法','撤回'):
        filled(details.get(f),f)
    return {**{k:details[k] for k in ('适用','例外','方法','撤回')},'状态':'候选','来源':p.name,'失败回执':digest(prior),'重测回执':digest(latest),
            '版本':latest['版本'],'证据':'待补充','复验':'待补充'}


def latest_checks(p,files):
    log=LOG/(p.name+'.checks.jsonl')
    safe(log)
    if not log.exists():
        return {}
    summary={}
    current=version(files)
    for line in log.read_text(encoding='utf8').splitlines():
        event=json.loads(line)
        summary[event['类型']+' '+event['输入'][:12]]=(
            event['结果'] if event['版本']==current else '历史版本，需重测')
    return summary
