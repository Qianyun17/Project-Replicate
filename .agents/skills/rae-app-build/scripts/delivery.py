"""Local versioned ZIP releases. Never run code while inspecting or installing."""
from hashlib import sha256
import json
import os
import shlex
import sys
import platform
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from project import safe, unique, HAND, folder, BASE
from stage import require, filled, digest, CODE, DATA, STATE, progress, held, BOARD_HOLDS, paused_projects, paused
from sync import verify

OUT = Path('.local/releases')
MANIFEST = 'manifest.json'
MAX = 50_000_000
TYPES = {'python':'.py','node':'.js','html':'.html'}


def check_name(name):
    parts=name.split('/')
    require(len(name)<220 and all(re.fullmatch(r'[\w .-]+',part) and
            not part.startswith(('.', ' ')) and not part.endswith(('.', ' ')) and
            not re.fullmatch(r'(?i:con|prn|aux|nul|com\d|lpt\d)',part.split('.')[0])
            for part in parts),'不安全或不兼容的包路径 '+name)


def launchers(kind,entry,*,legacy_windows_python=False):
    require(kind in TYPES and entry.endswith(TYPES[kind]) and entry.startswith(CODE),'启动类型或入口错误')
    check_name(entry)
    py = 'python3' if kind=='python' else 'node'
    win = 'py -3 -X utf8' if kind=='python' else 'node'
    if kind=='html':
        py,win='open','start ""'
    arguments = '' if kind == 'html' else ' "$@"'
    win_arguments = '' if kind == 'html' else ' %*'
    target = '"' + entry.replace('/', '\\') + '"'
    if kind == 'python' and not legacy_windows_python:
        probe = '-ISB -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1'
        lines = ['@echo off', 'setlocal DisableDelayedExpansion', 'chcp 65001 >nul || exit /b 1',
                 'cd /d "%~dp0" || exit /b 1', f'py -3 {probe}', 'if errorlevel 1 goto try_python',
                 f'py -3 -X utf8 {target} %*', 'exit /b %errorlevel%', ':try_python',
                 f'python {probe}', 'if errorlevel 1 (echo Python 3.11+ is required. 1>&2 & exit /b 1)',
                 f'python -X utf8 {target} %*', 'exit /b %errorlevel%']
    else:
        lines = ['@echo off', 'chcp 65001 >nul', 'cd /d "%~dp0"',
                 f'{win} {target}{win_arguments}', 'exit /b %errorlevel%']
    return {'启动.command': f'#!/bin/sh\ncd "$(dirname "$0")" || exit 1\n{py} "{entry}"{arguments}\n'.encode(),
            'Start.cmd': ('\r\n'.join(lines) + '\r\n').encode()}


PREVIEW = '本机技术预览，按清单中的源码入口核对。原项目说明中的交付入口可能不在包内。须另验实际输出与重开。'


def preview_notice(entry):
    return (
        "# 本机源码预览\n\n"
        f"本包入口为 `{entry}`，可用包根目录的 `启动.command`（macOS）或 `Start.cmd`（Windows）尝试启动。\n\n"
        "本包未包含 07 成品入口。下方是原项目说明，里面的成品路径和命令仅供参考。"
        "请先核对环境、依赖和所需参数，再按样本验证输出并重开。安装成功或退出码为零不能证明功能可用。\n"
        "\n---\n\n"
    ).encode()


def pack(p,files,config):
    import verified
    current = verified.is_current(files)
    if current:
        require(verified.complete(verified.verdict(files)), '尚未完整验收')
    require(len(progress(files))==7,'只打包已交付版本')
    entry=config['入口']
    kind=config['类型']
    paths=config['文件']
    require(isinstance(paths,list) and entry in paths,'显式列出入口和已审阅文件')
    names=paths+['README.md',HAND,'06 部署与运行/使用说明.md','07 成品与交付/版本记录.md']
    import comparison
    if comparison.NAME in files:
        names.append(comparison.NAME)
    data=launchers(kind,entry)
    for name in names:
        check_name(name)
        require(name.startswith(CODE) or name in names[len(paths):], '仅允许源码与标准交付说明')
        require(name in files and name.endswith(('.md','.py','.html','.css','.js','.json','.txt','.svg')),
                '仅纳入已审阅的文本源码与说明')
        verify(p/name,p)
        data[name]=files[name].encode()
    if current and verified.delivery(files)[0]:
        notice = preview_notice(entry)
        for name in ('README.md', verified.MANUAL):
            data[name] = notice + data[name]
    require(len({name.casefold() for name in data})==len(data),'路径大小写冲突')
    manifest={'项目':p.name,'阶段摘要':digest(files[STATE]),'入口':entry,'类型':kind,
              '用途':'本机技术预览；不代表独立验收或业务交付通过',
              '文件':{k:sha256(v).hexdigest() for k,v in data.items()}}
    data[MANIFEST]=json.dumps(manifest,ensure_ascii=False,sort_keys=True).encode()
    require(sum(map(len,data.values()))<=MAX,'文本包过大')
    safe(OUT)
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=OUT,suffix='.zip',delete=False) as f:
        path=Path(f.name)
        with ZipFile(f,'w',ZIP_DEFLATED) as z:
            for name,body in data.items():
                z.writestr(name,body)
    return {'包':str(path),'sha256':sha256(path.read_bytes()).hexdigest(),'文件数':len(data),
            '入口':entry,'用途':manifest['用途'],'提示':PREVIEW}


def local_launcher(meta, data):
    """Private installation only. Keep venv symlinks and avoid PATH lookup."""
    require(meta['类型']=='python', '本机 Python 启动仅适用于 Python 包')
    names = ('本机启动.command', 'LocalStart.cmd')
    for name in data:
        require(name.split('/')[0].casefold() not in {n.casefold() for n in names}, '本机启动文件冲突')
    exe = Path(sys.executable)
    require(exe.is_absolute() and exe.is_file() and not any(c in str(exe) for c in '\r\n'),
            '请核实本机 Python 环境')
    entry = meta['入口']
    check = ("import hashlib,pathlib,sys;"
             "h=lambda p:hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest();"
             f"sys.exit(0 if h(sys.executable)=='{sha256(exe.read_bytes()).hexdigest()}' "
             f"and h(sys.argv[1])=='{sha256(data[entry]).hexdigest()}' else 1)")
    if os.name == 'nt':
        require(exe.drive and len(exe.drive)==2 and not any(c in str(exe) for c in '"%^!&|<>'),
                '请改用已核实的 Python 绝对路径直接运行')
        target = str(Path(entry))
        lines = ['@echo off','setlocal DisableDelayedExpansion','chcp 65001 >nul || exit /b 1',
                 'cd /d "%~dp0" || exit /b 1',
                 f'"{exe}" -ISB -c "{check}" "{target}" 2>nul || (echo 请重新核实环境和入口 1>&2 & exit /b 1)',
                 f'"{exe}" -B -X utf8 "{target}" %*','exit /b %errorlevel%']
        return names[1], ('\r\n'.join(lines)+'\r\n').encode()
    py = shlex.quote(str(exe))
    lines = ['#!/bin/sh','cd "$(dirname "$0")" || exit 1',
             f'{py} -ISB -c "{check}" "{entry}" 2>/dev/null || {{ echo 请重新核实环境和入口 >&2; exit 1; }}',
             f'exec {py} -B -X utf8 "{entry}" "$@"']
    return names[0], ('\n'.join(lines)+'\n').encode()


def install(path,expected,write=False,*,local_python=False):
    require(not local_python or write, "本机启动只能用于安装")
    import io
    safe(path)
    require(path.stat().st_size<=MAX+1000000,'文件超限')
    raw=path.read_bytes()
    require(sha256(raw).hexdigest()==expected,'请核对可信来源提供的包摘要')
    with ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)==len({n.casefold() for n in names}) and
                sum(i.file_size for i in z.infolist())<=MAX,'重复路径或超限')
        for name in names:
            check_name(name)
        meta=json.loads(z.read(MANIFEST),object_pairs_hook=unique)
        require(set(names)==set(meta['文件'])|{MANIFEST} and MANIFEST not in meta['文件'],'目录不符')
        data={n:z.read(n) for n in meta['文件']}
        require({k:sha256(v).hexdigest() for k,v in data.items()}==meta['文件'],'内容不符')
        require(meta['入口'] in data,'入口缺失')
        launch = launchers(meta['类型'], meta['入口'])
        if meta['类型'] == 'python' and data.get('Start.cmd') != launch['Start.cmd']:
            launch = launchers(meta['类型'], meta['入口'], legacy_windows_python=True)
        for name, expected_launcher in launch.items():
            require(data.get(name) == expected_launcher, '启动器被替换')
    require(not paused(meta['项目'],paused_projects(Path(BOARD_HOLDS).read_bytes())),'项目暂停')
    local=folder(meta['项目'])
    for existing in Path(BASE).glob('P*'):
        if existing.name.split()[0]!=local.name.split()[0]:
            continue
        safe(existing)
        note='00 项目管理/接手核对.md'
        safe(existing/note)
        safe(existing/'00 项目管理/暂停.md')
        require(not (existing/'00 项目管理/暂停.md').exists() and
                not held({note:(existing/note).read_text(encoding='utf8') if (existing/note).exists() else ''}),
                '本地项目暂停')
    result={'项目':meta['项目'],'入口':meta['入口'],'用途':PREVIEW,'完整性':'与提供的摘要一致，尚未运行'}
    if write:
        if local_python:
            local_name, local_data = local_launcher(meta, data)
        dest=OUT/expected
        safe(dest)
        dest.mkdir(parents=True,exist_ok=False)
        for name,body in data.items():
            target=dest/name
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                stream.write(body)
        (dest/'启动.command').chmod(0o755)
        if local_python:
            launcher = dest/local_name
            with launcher.open('xb') as stream:
                stream.write(local_data)
            if os.name != 'nt':
                launcher.chmod(0o700)
            result['本机启动'] = local_name
            result['本机说明'] = '仅当前环境，勿公开。启动前另核依赖和文件，环境变化请重新核实。'
        result['新目录']=str(dest)
    return result


def handoff(p,files,revision,method,client):
    filled(client,'当前客户端')
    records=progress(files)
    return {'项目':p.name,'提交':revision,'方法':method,'阶段数':len(records),
            '项目摘要':digest(files),'交接摘要':digest(files.get(HAND,'')),'客户端':client,
            '系统':platform.system()+' '+platform.machine(),'功能摘要':digest(files.get(DATA,''))}


def compare_handoff(before,now):
    differences=[k for k in now if k not in ('客户端','系统') and now[k]!=before.get(k)]
    require(set(before)==set(now),'交接字段缺失或多余')
    return {'差异':differences,'客户端标识变化':before.get('客户端')!=now['客户端'],
            '系统标识变化':before.get('系统')!=now['系统'],
            '结论':'版本不一致，请核查' if differences else '副本一致',
            '仍需实测':['另一设备独立启动','新 AI 复述待办及限制','修改一项需求并回归','重开验证与用户确认']}
