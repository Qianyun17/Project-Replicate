"""Trusted host only. Never discover authority in the checkout or fetch a missing object."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

import project
import receipt
import stage


def pin(read):
    """Bind one invocation to a separately authenticated release, including revocation checks."""
    if read is None:
        return None
    stamp = None

    def current():
        import rae
        nonlocal stamp
        data = read()
        stage.require(isinstance(data, dict), '未核发布来源')
        if stamp is None:
            stamp = stage.digest(data)
        stage.require(stage.digest(data) == stamp and rae.ROOT == Path.cwd() and data.get('root') == str(Path.cwd())
                      and data.get('installation') == receipt.installation_id()
                      and data.get('method') == rae.release() == json.loads(Path('.local/rae-setup.json').read_bytes())['方法']
                      and type(data.get('expires')) is int and time.time() < data['expires']
                      and isinstance(data.get('trees'), dict) and data['trees']
                      and re.fullmatch('[a-f0-9]{40}', data.get('head','')), '发布依据变化或过期')
        return data
    return current


def git(*args):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_REPLACE_OBJECTS='1',
               GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='', GIT_TERMINAL_PROMPT='0',
               GIT_CEILING_DIRECTORIES=str(Path.cwd().parent))
    result = subprocess.run(['git','-c','core.fsmonitor=false','--literal-pathspecs',*args],
                            env=env, capture_output=True, timeout=15)
    stage.require(result.returncode == 0, '交付基线待核')
    return result.stdout


def tree(path, head, oid):
    name = path.as_posix()
    stage.require(re.fullmatch('[a-f0-9]{40}',oid)
                  and git('ls-tree','-z',head,'--',name) == f'040000 tree {oid}\t{name}\0'.encode(),
                  '交付目录版本不符')
    expected = {}
    index = []
    for record in git('ls-tree','-rz',head,'--',name).split(b'\0')[:-1]:
        meta, raw = record.split(b'\t',1)
        mode, kind, blob = meta.split()
        stage.require(kind == b'blob' and mode in (b'100644',b'100755'), '交付含非普通文件')
        expected[raw] = (mode,blob)
        index.append(mode+b' '+blob+b' 0\t'+raw+b'\0')
    stage.require(expected and git('ls-files','--stage','-z','--',name) == b''.join(index),
                  '交付暂存区变化')
    dirs = {d for raw in expected for d in Path(raw.decode()).parents}
    def visit(p):
        info = p.lstat()
        stage.require(not getattr(info,'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                      '交付目录重定向')
        if stat.S_ISDIR(info.st_mode):
            stage.require(p in dirs, '交付目录增加')
            children = list(p.iterdir())
            stage.require(children, '交付含额外空目录')
            for child in children:
                visit(child)
            return
        key = p.as_posix().encode()
        stage.require(key in expected and stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                      '交付文件类型或路径变化')
        mode,blob = expected.pop(key)
        data = p.read_bytes()
        stage.require((os.name == 'nt' or bool(info.st_mode & stat.S_IXUSR) == (mode == b'100755'))
                      and hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest().encode() == blob,
                      '交付文件变化')
    visit(path)
    stage.require(not expected, '交付文件缺失')


def check(current, candidates):
    data = current()
    stage.require(set(data['trees']) == {p.name for p in candidates}, '额外目标与已核发布范围不符，先核未完成登记')
    def confirm():
        stage.require(Path(git('rev-parse','--show-toplevel').decode().rstrip('\r\n')).resolve() == Path.cwd()
                      and git('rev-parse','HEAD').decode().strip() == data['head'], '交付根或版本不符')
    confirm()
    for p in candidates:
        stage.require(project.folder(p.name) == p, '交付路径不符')
        tree(p, data['head'], data['trees'][p.name])
    confirm()
    current()
