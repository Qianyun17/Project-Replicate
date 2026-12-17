"""Local versioned ZIP releases. Never run code while inspecting or installing."""
from hashlib import sha256
import json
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


def launchers(kind,entry):
    require(kind in TYPES and entry.endswith(TYPES[kind]) and entry.startswith(CODE),'启动类型或入口错误')
    check_name(entry)
    py = 'python3' if kind=='python' else 'node'
    win = 'py -3' if kind=='python' else 'node'
    if kind=='html':
        py,win='open','start ""'
    return {'启动.command': f'#!/bin/sh\ncd "$(dirname "$0")" || exit 1\n{py} "{entry}"\n'.encode(),
            'Start.cmd': ('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\n'+win+' "'+
                          entry.replace('/','\\')+'"\r\nif errorlevel 1 pause\r\n').encode()}


def pack(p,files,config):
    import verified
    if verified.is_current(files):
        require(verified.complete(verified.verdict(files)), '尚未完整验收')
    require(len(progress(files))==7,'只打包已交付版本')
    entry=config['入口']
    kind=config['类型']
    paths=config['文件']
    require(isinstance(paths,list) and entry in paths,'显式列出入口和已审阅文件')
    names=paths+['README.md',HAND,'06 部署与运行/使用说明.md','07 成品与交付/版本记录.md']
    data=launchers(kind,entry)
    for name in names:
        check_name(name)
        require(name.startswith(CODE) or name in names[len(paths):], '仅允许源码与标准交付说明')
        require(name in files and name.endswith(('.md','.py','.html','.css','.js','.json','.txt','.svg')),
                '仅纳入已审阅的文本源码与说明')
        verify(p/name,p)
        data[name]=files[name].encode()
    require(len({name.casefold() for name in data})==len(data),'路径大小写冲突')
    manifest={'项目':p.name,'阶段摘要':digest(files[STATE]),'入口':entry,'类型':kind,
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
    return {'包':str(path),'sha256':sha256(path.read_bytes()).hexdigest(),'文件数':len(data)}


def install(path,expected,write=False):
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
        for k,v in launchers(meta['类型'],meta['入口']).items():
            require(data.get(k)==v,'启动器被替换')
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
    result={'项目':meta['项目'],'入口':meta['入口'],'完整性':'与提供的摘要一致，尚未运行'}
    if write:
        dest=OUT/expected
        safe(dest)
        dest.mkdir(parents=True,exist_ok=False)
        for name,body in data.items():
            target=dest/name
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                stream.write(body)
        (dest/'启动.command').chmod(0o755)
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
