"""Portable entry point. Configuration and reports stay out of tracked files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[2]
S = ROOT/'.agents/skills/rae-app-build/scripts'
sys.path.insert(0, str(S))
import audit
import replicate
import checks
import resources
import stage
from project import read, folder, DATA, BASE
from coordination import metrics

SCENARIOS = '读取入口 无聊天接手 单模型自审 多模型回执 禁止跳阶段 需求变化 尊重暂停 查找模块 排除撤回 过期证据 环境修复 缺权限 换设备 复盘 新对话维护'.split()
CLIENTS = ['Codex','Cursor','Claude Code','Gemini Antigravity','Grok Build']


def tool(*args):
    try:
        return subprocess.check_output(args, timeout=12, stderr=subprocess.DEVNULL,
                                       encoding='utf8').strip()
    except (OSError, subprocess.SubprocessError):
        return None


def report(rows, events):
    result = {'功能数': len(rows), '通过': sum(r['验收']=='通过' for r in rows.values()),
              '复用': metrics(rows)}
    for kind in ('业务','授权','技术'):
        items = [x for x in events if x['类型']==kind]
        result[kind] = {'次数': len(items), '分钟': sum(x['分钟'] for x in items)} if events else None
    return result


def doctor():
    from continuity import catalog
    paths = sorted([*S.glob('*.py'), *ROOT.glob('.agents/skills/*/SKILL.md'),
                    *ROOT.glob('02 */*.md'), ROOT/'AGENTS.md', ROOT/'00 工作台/系统配置/start.py', ROOT/'.agents/skills/rae-app-teardown/scripts/load.py',
                    ROOT/'启动.command', ROOT/'Start.ps1', *ROOT.glob('03 */可复用资产.json'),
                    *ROOT.glob('03 */项目模板/*.json')])
    if (ROOT/'00 工作台/系统配置/rae.py').is_file():
        paths += [ROOT/'00 工作台/系统配置/rae.py']
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(ROOT).as_posix().encode()+b'\0'+path.read_bytes()+b'\0')
    tools = {x: bool(shutil.which(x)) for x in 'git node gh codex cursor claude agy grok'.split()}
    try:
        browser = webbrowser.get().name
    except webbrowser.Error:
        browser = '未识别，请使用系统浏览器打开启动时显示的地址'
    method=digest.hexdigest()
    if (ROOT/'00 工作台/rae-release.sha256').is_file():
        import rae
        method=rae.installation()
    return {'版本':'6.3.0', '系统':platform.system(),'Python':platform.python_version(),
            '本机命令（不代表登录）':tools,'浏览器':browser,'方法摘要':method,
            '提交':tool('git','rev-parse','HEAD'),'经验':list(catalog(ROOT)),
            '暂停':stage.paused_projects(Path(stage.BOARD_HOLDS).read_bytes()),
            '应用':sorted(p.name for p in Path(BASE).glob('*') if p.is_dir() and (p/DATA).is_file()),
            '提示':'模型、Notion、GitHub 授权由当前 AI 核实，缺 Git 时用官网下载的 ZIP。按目标项目选择依赖。'}


def main():
    os.chdir(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument('project', nargs='?')
    parser.add_argument('--base')
    parser.add_argument('--online', action='store_true')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--upgrade', action='store_true', help='在审阅后的新版本配置本地环境并运行体系回归')
    action.add_argument('--run', action='store_true')
    action.add_argument('--new', metavar='目标', help='在明确复刻授权后新建项目，不覆盖现有项目')
    action.add_argument('--test', action='store_true', help='执行已审阅的本方 Python 回归测试')
    parser.add_argument('--eval', action='store_true')
    args = parser.parse_args()
    if (args.run or args.test or args.new is not None) and not args.project:
        parser.error('须指定项目编号与名称')
    data = doctor()
    if args.online or args.upgrade:
        ref='refs/heads/main'
        remote=tool('git','ls-remote','https://github.com/Qianyun17/Project-Replicate.git',ref)
        tip=remote.split()[0] if remote else None
        data['更新核对']={'远端':tip,'相同':tip==data['提交'] if tip else None,
                      '本地修改':tool('git','status','--short'),
                      '差异':tool('git','diff','--stat','HEAD',tip) if tip else None}
        print(json.dumps(data['更新核对'],ensure_ascii=False),file=sys.stderr)
    if args.upgrade:
        import cycle
        result = cycle.upgrade(ROOT, data['方法摘要'])
        print(result)
        sys.exit(0 if result['ok'] else 1)
    if args.new is not None:
        if args.base:
            parser.error('新建项目不能同时指定历史基线')
        if (ROOT/'00 工作台/系统配置/rae.py').exists():
            import preflight
            parser.error('先按 README 核对安装和权限。\n' + preflight.command_prefix() + '-B -X utf8 \"00 工作台/系统配置/rae.py\" begin 产品名 目标链接')
        replicate.create(args.project,args.new)
    if args.test:
        result = replicate.regression(args.project)
        print(json.dumps(result,ensure_ascii=False))
        sys.exit(0 if result['结果']=='测试通过' else 1)
    if args.online:
        data['开发基线'] = tool('git','ls-remote','https://github.com/Qianyun17/Project-Replicate.git',
                               'refs/heads/main')
        data['仓库角色'] = tool('gh','repo','view','Qianyun17/Project-Replicate','--json','viewerPermission',
                              '--jq','.viewerPermission')
    if args.eval:
        data['行为评测'] = {f'A{i:02} {s}':dict.fromkeys(CLIENTS,'未验证')
                          for i,s in enumerate(SCENARIOS,1)}
    if args.project:
        p = folder(args.project)
        review = audit.audit(args.project,args.base,[])
        data['接手'] = review
        if '状态' not in review:
            files = stage.snapshot(p)
            data['下一步'] = replicate.guidance(files)[1]
            data['环境检查'] = checks.environment(files)
            data['复测记录'] = checks.latest_checks(p,files)
            if resources.INDEX.exists():
                data['可用资产'] = resources.resources([])
            data['本机回归'] = replicate.latest(args.project,files)
            if (p/DATA).exists():
                events = p/'00 项目管理/人工事件.json'
                stage.safe(events)
                data['指标'] = report(read(p/DATA),json.loads(events.read_text(encoding='utf8')) if events.exists() else [])
            if args.run:
                stage.require(len(stage.progress(files)) == 7, '仅可启动已交付版本')
                import verified
                entry = stage.CODE + 'app.py'
                if verified.is_current(files):
                    entry = verified.release_entry(files)
                    stage.require(entry.endswith('.py'), '请按 06 部署与运行/使用说明.md 使用对应运行环境')
                stage.require(stage.snapshot(p) == files, '启动前项目内容发生变化，请重新核对')
                subprocess.run([sys.executable, '-B', p / entry], check=True)
                return
    print(json.dumps(data,ensure_ascii=False,indent=2))


if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.exit('请核对项目及其证据：'+str(error))
