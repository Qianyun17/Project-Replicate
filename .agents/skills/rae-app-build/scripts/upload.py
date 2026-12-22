"""Prepare a public progress note. Never grant permission, run a project or sign acceptance."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote
from html import escape

import delivery_scope
import intake
import project
import project_layout
import stage
from stage import git, require
from sync import SECRET

NOTE = '本次上传.md'
LINK = project_layout.UPLOAD_LINK
FIELDS = ('本版内容与使用方法', '功能对比', '项目验收标准', '实际验收结果', '问题与修复', '后续计划', '案例与材料')
PRIVATE = re.compile(r'(^|/)(private|credentials[^/]*|id_rsa[^/]*|id_ed25519[^/]*|\.npmrc|\.ssh)(/|$)', re.I)

PRIVATE_HOME = re.compile(
    r"""(?<![\w/.:%-])(?:file:/+)?(?:/+(?:Users|home)/|[a-z]:[/\\]+Users[/\\]+)[^/\\\s<>"']+""",
    re.I,
)


def entries(path, rev):
    raw = git('ls-tree', '-rz', rev, '--', path.as_posix() + '/')
    return {name.decode().removeprefix(path.as_posix()+'/'): meta
            for part in raw.split(b'\0') if part for meta, name in [part.split(b'\t', 1)]}


def read(tree, name):
    return git('cat-file', 'blob', tree[name].split()[2].decode())


def layout_material(tree):
    empty_blob = subprocess.check_output(['git', 'hash-object', '--stdin'], input=b'').strip()
    files = set()
    notes = set()
    readme = ''
    for name in project_layout.public_names(tree):
        mode, _, oid = tree[name].split()
        if mode not in (b'100644', b'100755') or oid == empty_blob:
            continue
        if Path(name).suffix.lower() in ('.md', '.markdown', '.txt', '.rst'):
            try:
                body = read(tree, name).decode('utf-8-sig')
            except UnicodeDecodeError:
                continue
            if not body.strip():
                continue
            if name == 'README.md':
                readme = body
            if project_layout.delivery_note_path(name) and project_layout.readable_note(body):
                notes.add(name)
        files.add(name)
    return files, readme, notes


def header(path, tree):
    # Git modes and object IDs bind the reviewed bytes, including binary files.
    digest = stage.digest({name: meta.decode() for name, meta in tree.items() if name != NOTE})
    return (f'# {path.name} · 本次上传\n\n'
            '本次仅上传当前版本，不代表验收通过。旧验收结论只适用于当时版本。\n\n'
            f'本版文件摘要（不含本说明） `{digest}`\n')


def check_files(old, tree):
    readme = read(tree, 'README.md') if 'README.md' in tree else b''
    require(any(f']({name})'.encode() in readme for name in (NOTE, quote(NOTE), './'+NOTE, './'+quote(NOTE))),
            '请在项目 README.md 加入 ' + LINK)
    check_project_flags(old, tree)
    for meta in tree.values():
        require(meta.split()[0] in (b'100644', b'100755'), '不得上传链接或子模块')


def check_project_flags(*versions):
    for version in versions:
        flags = {k: read(version, k).decode('utf-8-sig')
                 for k in (stage.HOLD, intake.NOTE) if k in version}
        require(not stage.held(flags) and not intake.withdrawal(flags), '暂停或撤回待核')


def inspect_blob(name, data):
    require(not PRIVATE.search(name) and '/00 项目管理/执行/' not in name
            and all(not p.startswith('.') or p == '.gitignore' for p in name.split('/')),
            '请排除本机工作记录及私件')
    check_secret(data)


def check_secret(data):
    text = data.decode('utf-8', 'replace').replace('\0', '')
    require(not SECRET.search(text), '疑似凭据，请核实并移除敏感内容')
    if PRIVATE_HOME.search(text):
        print('提示：疑似本机用户目录路径，公开前请核对并脱敏。', file=sys.stderr)


def render(path, tree, notes):
    require(type(notes) is dict and notes.keys() <= set(FIELDS)
            and all(type(x) is str and x.strip() for x in notes.values()), '请核对公开摘要字段')
    text = header(path, tree)
    for key in FIELDS:
        text += f'\n## {key}\n\n' + notes.get(key, '本次未提供，待核。').strip() + '\n'
    links = [name for name in sorted(tree) if name != NOTE and
             (name == '原版与复刻版功能对比表.md' or name.startswith('05 测试与验收/')
              or name.endswith(('验收.json', '验收标准.md', '验收结果.md', '问题与修复记录.md', '后续开发计划.md')))]
    if links:
        text += '\n## 随附材料（含历史记录，适用版本见原文）\n\n'
        for name in links:
            label = escape(name).replace('[', '&#91;').replace(']', '&#93;')
            text += f'- [{label}]({quote(name)})\n'
    check_secret(text.encode())
    return text


def check(path, base, head, paused):
    tree = entries(path, head)
    if NOTE not in tree:
        return False
    require(not paused, '项目处于暂停状态')
    delivery_scope.inspect(Path.cwd(), path.name, head, base, inspect_blob=inspect_blob)
    check_files(entries(path, base), tree)
    text = read(tree, NOTE).decode('utf-8-sig').replace('\r\n', '\n')
    require(text.startswith(header(path, tree)), '候选已变，请用当前暂存内容重新整理本次上传说明')
    for key in FIELDS:
        if f'\n## {key}\n' not in text:
            print('请核实材料', key)
    missing, unlinked, no_notes = project_layout.layout_gaps(*layout_material(tree))
    if missing:
        print('目录资料待补：' + '、'.join(missing), file=sys.stderr)
    if unlinked:
        print('项目 README 缺少有效分节链接：' + '、'.join(unlinked), file=sys.stderr)
    if no_notes:
        print('07 缺少可读交付说明或等价的版本记录。', file=sys.stderr)
    print(path, '仅核上传范围与本版材料，项目验收另计')
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name')
    parser.add_argument('--prepare-layout', action='store_true',
                        help='从已审暂存材料补充项目目录说明，不暂存或生成上传回执')
    args = parser.parse_args()
    path = project.folder(args.name)
    require(not git('rev-parse', '--show-prefix').strip(), '请在独立交付仓库根运行')
    tree = entries(path, git('write-tree').decode().strip())
    if args.prepare_layout:
        require(tree, '请先暂存本次已审项目材料')
        approved, _, delivery_notes = layout_material(tree)
        check_project_flags(entries(path, 'HEAD'), tree)
        holds = stage.paused_projects(git('show', 'HEAD:' + stage.BOARD_HOLDS))
        holds.update(stage.paused_projects(Path(stage.BOARD_HOLDS).read_bytes()))
        require(not stage.paused(path.name, holds), '暂停或撤回待核')
        changed, warnings = project_layout.prepare(path, approved, upload=True, delivery_notes=delivery_notes)
        for warning in warnings:
            print(warning, file=sys.stderr)
        print('目录整理结果，审阅后仅暂存本项目：' + ('、'.join(changed) or '无变更'))
        return
    notes = delivery_scope.strict_json(sys.stdin.buffer.read())
    check_files(entries(path, 'HEAD'), tree)
    text = render(path, tree, notes)
    with (path / NOTE).open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(text)
    print('已生成本机说明，核对后仅暂存本项目。未提交、未推送、未签收。')


if __name__ == '__main__':
    main()
