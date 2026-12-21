"""Read only a frozen, controller-verified batch. No project-supplied manifest."""
import hashlib
import os
import stat
from pathlib import Path

import independent
from stage import require


def identity(path, *, folder=False, info=None):
    st = path.lstat() if info is None else info
    require(not getattr(st, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and (stat.S_ISDIR(st.st_mode) if folder else
                 stat.S_ISREG(st.st_mode) and st.st_nlink == 1), '回件目录或原件类型异常')
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def pending(events, binding, actors):
    require(set(actors) == {'dispatch','operator','reviewer'}
            and all(type(x) is str and x.strip() == x and x for x in actors.values())
            and actors['operator'] != actors['reviewer'], '须核两独立角色和派单')
    closed = {e['lock_id'] for e in events if e['kind'] in ('review','withdraw')}
    ids = []
    for e in events:
        if e['kind'] != 'lock' or e['authority']['dispatch'] != actors['dispatch'] or e['id'] in closed:
            continue
        require(e['authority'] == {**binding, **actors} and e['reviewer'] == actors['reviewer'],
                '同一派单角色或归属不符')
        key = e['id']
        require(type(key) is str and 0 < len(key) <= 100 and key.isascii()
                and key.replace('-', '').isalnum() and not os.path.isabs(key)
                and key.upper() not in {'CON','PRN','AUX','NUL'}
                and not (key[:3].upper() in ('COM','LPT') and len(key)==4 and key[-1].isdigit()),
                '原锁编号不可作回件名')
        ids.append(key)
    require(ids and len(set(i.lower() for i in ids)) == len(ids), '无待收委托或锁号冲突')
    return ids


def read_pinned(p):
    before = identity(p)
    with p.open('rb') as f:
        opened = identity(p, info=os.fstat(f.fileno()))
        # Windows path and handle ctime can describe different events.
        fields = 4 if os.name == "nt" else 5
        require(opened[:fields] == before[:fields], '打开时原件已变')
        data = f.read()
        require(identity(p,info=os.fstat(f.fileno())) == opened and before == identity(p), '读取中原件已变')
    return data, before


def role_files(folder, role, keys, manifest, actor):
    require(isinstance(manifest,dict) and set(manifest) in (
        {'actor','files'}, {'actor','files','concat'}) and manifest['actor'] == actor
        and type(manifest['files']) is dict and set(manifest['files']) == keys, '角色或逐件摘要不齐')
    expected = {k+'.json' for k in keys}
    names = {p.name for p in folder.iterdir()}
    require(expected <= names and names - expected <= (keys if role=='execution' else set()),
            '原件目录与该角色应收件不符')
    pins = {name:identity(folder/name,folder=True) for name in names - expected}
    raw = {}
    for key in keys:
        p = folder/(key+'.json')
        data, before = read_pinned(p)
        require(independent.sha(data) == manifest['files'][key], '原件与逐件摘要不符')
        raw[key] = data
        pins[p.name] = before
    if 'concat' in manifest:
        group = manifest['concat']
        require(type(group) is dict and set(group)=={'order','sha256'}
                and type(group['order']) is list and len(group['order']) == len(keys)
                and set(group['order']) == keys, '拼接次序须逐件明确且无重复')
        check = hashlib.sha256()
        for key in group['order']:
            check.update(raw[key])
        require(check.hexdigest() == group['sha256'], '原生拼接摘要不符')
    return raw, pins


def read(record, ids, actors):
    decisions = record['decisions']
    require(type(decisions) is dict and set(decisions) == set(ids)
            and all(d in ('实测','不适用') for d in decisions.values()), '派单裁决未逐锁对应')
    roles = dict(original=actors['reviewer'], execution=actors['operator'], review=actors['reviewer'])
    manifests = record['manifests']
    require(type(manifests) is dict and set(manifests) == set(roles), '须分角色核验三份清单')
    local = Path.cwd()/'.local'
    root = Path(record['directory'])
    require(str(root) == record['directory'] and root.parent == local and root.name not in ('.','..')
            and ':' not in root.name and '\\' not in root.name and not root.name.endswith((' ','.')),
            '须为当前安装 .local 下独立回件目录')
    # .local may contain unrelated writers. Pin its physical identity only.
    parent = identity(local,folder=True)[:2]
    dirs = [root] + [root/r for r in roles]
    before = [identity(p,folder=True) for p in dirs]
    require(root.resolve(strict=True) == root and {p.name for p in root.iterdir()} == set(roles),
            '回件根须只含三个角色目录')
    packets = {k:dict(id=k,decision=decisions[k],bytes={},hashes={}) for k in ids}
    pins = {}
    for role, actor in roles.items():
        keys = {k for k in ids if role != 'execution' or decisions[k]=='实测'}
        data,pins[role] = role_files(root/role, role, keys, manifests[role], actor)
        for key,value in data.items():
            packets[key]['bytes'][role] = value
            packets[key]['hashes'][role] = manifests[role]['files'][key]
    require(before == [identity(p,folder=True) for p in dirs]
            and parent == identity(local,folder=True)[:2], '回件目录已变')
    return list(packets.values()), (parent,before,pins)
