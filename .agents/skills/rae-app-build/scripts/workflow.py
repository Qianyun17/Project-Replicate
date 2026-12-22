"""Scoped execution tools. Use the shared seven-stage ledger and pause rules."""
import argparse
import json
from pathlib import Path
import sys
import subprocess
from zipfile import BadZipFile

import checks
import delivery
import preflight
import resources
import specification as spec
import stage
from project import DATA, read, safe, folder
from replicate import guidance


def execute(args):
    action=args.action
    local_python = getattr(args,'local_python',False)
    stage.require(not local_python or action=='install','--local-python 仅用于 install')
    if action=='search':
        return spec.search(args.query)
    if action=='assets':
        return resources.resources(args.term)
    safe(Path(stage.BOARD_HOLDS))
    if action in ('verify','install'):
        stage.require(args.input and args.sha,'缺少 --input 或 --sha')
        return delivery.install(args.input,args.sha,action=='install',local_python=local_python)
    stage.require(args.project,'指定本方项目')
    p=folder(args.project)
    stage.require(p.is_dir(),'项目不存在')
    stage.require(not stage.paused(p.name,stage.paused_projects(Path(stage.BOARD_HOLDS).read_bytes())),'已暂停')
    files=stage.snapshot(p)
    stage.require(not stage.held(files),'已暂停')
    rows=read(p/DATA)
    n,tip=guidance(files)
    import verified, intake
    if verified.is_current(files) and action in ('first','tasks','cycle','handoff','bundle','export-first','import-first'):
        stage.require(action not in ('export-first','import-first'),'6.0 直接携带项目与执行证据，不导入旧手填进度')
        if action in ('first','tasks','cycle') or n<7:
            return intake.display(files, {**verified.verdict(files),'执行入口':preflight.command_prefix() + '-B -X utf8 \"00 工作台/系统配置/rae.py\" next "' + p.name + '"'})
    if action in ('export-first','import-first','first','handoff','cycle','tasks'):
        from first import ledger, transfer
        home=Path('.local')/'first'/p.name
        safe(home)
        if action=='export-first':
            return transfer(home,p.name)
        if action=='import-first':
            stage.require(args.input,'需要私有进度文件')
            return transfer(home,p.name,spec.read_object(args.input))
        checklist=[] if verified.is_current(files) else ledger(home,n,action=='first')
        if action=='first':
            return {'记录':str(home),'首次真实复刻随项目完成清单':checklist}
    if action=='env':
        return checks.environment(files)
    if action in ('node','sql','ui'):
        return checks.execute(action,p,files,args.input)
    config=spec.read_object(args.input) if args.input else {}
    if action in ('handoff','bundle','cycle'):
        from start import doctor
        info=doctor()
        stage.require(info['提交'],'无法核实提交')
        if action!='handoff':
            import cycle
            package=cycle.bundle(p,files,info['提交'],info['方法摘要'])
            if args.input:
                diff = sorted(k for k in set(config)|set(package) if config.get(k)!=package.get(k))
                return intake.display(files, {'差异': diff})
            if verified.is_current(files) and intake.withdrawal(files):
                return intake.display(files, verified.verdict(files))
            dest=Path('.local')/'handoff'/(cycle.sha(cycle.encode(package))+'.json')
            cycle.save(dest,cycle.encode(package))
            if action=='bundle':
                return {'交接包':str(dest)}
            db=cycle.Controller(Path('.local'))
            try:
                return {'首次真实复刻随项目完成清单':checklist,'交接包':str(dest),**cycle.inspect_project(db,Path.cwd(),p,files,package)}
            finally:
                db.db.close()
        current=delivery.handoff(p,files,info['提交'],info['方法摘要'],args.client)
        print('首次真实复刻随项目完成清单',[(r['任务'],r['状态']) for r in checklist],file=sys.stderr)
        result = delivery.compare_handoff(config,current) if args.input else current
        return intake.display(files, result)
    if action in ('release','rollback'):
        import cycle
        stage.require(len(stage.progress(files))==7,'仅处理已交付项目')
        if action=='release':
            return cycle.release(p,files,config,cycle.installed)
        pointer=delivery.OUT/(cycle.sha(p.name.encode())+'.json')
        cycle.rollback(pointer,cycle.installed)
        return {'当前版本':json.loads(pointer.read_bytes())['version']}
    if action=='pack':
        return delivery.pack(p,files,config)
    if action=='lesson':
        return checks.candidate(p,config)
    if action=='tasks':
        return {'首次真实复刻随项目完成清单':checklist,'有效阶段':n,'下一步':tip,**resources.route(files,rows,config)}
    if action=='review':
        stage.require(n>=2,'先完成产品理解')
        return resources.quorum(files,rows,config)
    inventory=config['原版清单']
    if action=='spec':
        return spec.compile_rows(inventory)
    if action=='plan':
        design=config['方案']
        return {'缺口':spec.gaps(rows,inventory,design),'草案':spec.plan_text(rows,design)}
    return spec.compare(files,rows,inventory,config['原版实测'],config['本方实测'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices='export-first import-first first env spec plan compare search node sql ui lesson assets tasks review pack verify install handoff cycle bundle release rollback'.split())
    parser.add_argument('project',nargs='?')
    parser.add_argument('--input',type=Path)
    parser.add_argument('--term',action='append',default=[])
    parser.add_argument('--query',default='')
    parser.add_argument('--sha')
    parser.add_argument('--client')
    parser.add_argument('--local-python',action='store_true',help='安装时为已核实的当前 Python 生成私有启动器')
    args=parser.parse_args()
    sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
    try:
        result=execute(args)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if result.get('结果')=='未通过' or any(result.get(k) for k in ('差异','待办','缺口')):
            sys.exit(1)
    except (ValueError,KeyError,TypeError,AttributeError,OSError,BadZipFile,subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
