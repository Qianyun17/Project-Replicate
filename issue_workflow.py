"""Portable, project-local issue history. No network or credentials required."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid

ROOT = Path(__file__).resolve().parent
RULE = '02 应用复刻与开发/问题记录与续作.md'
MARK = '<!-- RAE issue workflow v1 -->'


def connect(root):
    folder = root / '.local' / 'issue-workflow'
    folder.resolve().relative_to(root.resolve())
    if folder.is_symlink() or (root / '.local').is_symlink() or (folder / 'issues.db').is_symlink():
        raise ValueError('记录路径为符号链接，保留现场并核对')
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / 'issues.db', timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, issue TEXT, revision INTEGER, data TEXT, UNIQUE(issue,revision))')
    return db


def evidence(root, names):
    out = {}
    for name in names:
        raw = root / name
        if raw.is_symlink():
            raise ValueError('不接收符号链接证据')
        p = raw.resolve()
        rel = p.relative_to(root.resolve()).as_posix()
        if not p.is_file() or p.is_symlink():
            raise ValueError('证据必须是工作区内的实际文件')
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def latest(db, project=None):
    rows = db.execute('SELECT data FROM events WHERE seq IN (SELECT MAX(seq) FROM events GROUP BY issue) ORDER BY seq').fetchall()
    return [r for (raw,) in rows if (r := json.loads(raw)) and (project is None or r['project'] == project)]


def record(root, project, title, detail, files):
    if not all(x.strip() for x in (project, title, detail)):
        raise ValueError('项目、问题、影响与关闭条件不得为空')
    row = dict(id='I-' + uuid.uuid4().hex[:12], revision=1, project=project, title=title,
               detail=detail, state='open', note='发现', evidence=evidence(root, files), time=time.time_ns())
    with connect(root) as db:
        db.execute('INSERT INTO events(issue,revision,data) VALUES(?,?,?)', (row['id'], 1, json.dumps(row, ensure_ascii=False)))
    return row


def transition(root, issue, revision, state, note, files):
    if state not in ('open', 'fixed', 'verified', 'closed') or not note.strip():
        raise ValueError('需要有效状态和处理/复验说明')
    with connect(root) as db:
        db.execute('BEGIN IMMEDIATE')
        rows = [r for r in latest(db) if r['id'] == issue]
        if not rows:
            raise ValueError('问题不存在')
        old = rows[0]
        if old['revision'] != revision:
            raise ValueError('版本已变，请先查回最新记录')
        allowed = {'open': {'fixed'}, 'fixed': {'verified', 'open'}, 'verified': {'closed', 'open'}, 'closed': {'open'}}
        if state not in allowed[old['state']]:
            raise ValueError('须按发现→修复→复验→关闭顺序；失败可重开')
        proof = evidence(root, files)
        if state in ('fixed', 'verified') and not proof:
            raise ValueError('修复与复验必须附实际文件证据')
        if state == 'closed':
            if not old['evidence'] or evidence(root, old['evidence']) != old['evidence']:
                raise ValueError('复验证据已变，必须重开并重新复验')
            proof = old['evidence']
        row = {**old, 'revision': revision + 1, 'state': state, 'note': note, 'evidence': proof, 'time': time.time_ns()}
        db.execute('INSERT INTO events(issue,revision,data) VALUES(?,?,?)', (issue, row['revision'], json.dumps(row, ensure_ascii=False)))
    return row


def status(root, project=None):
    with connect(root) as db:
        rows = latest(db, project)
    for row in rows:
        try:
            row['evidence_current'] = evidence(root, row['evidence']) == row['evidence']
        except (OSError, ValueError):
            row['evidence_current'] = False
        row['attention'] = row['state'] != 'closed' or not row['evidence_current']
    return rows


def setup(root):
    # Preserve existing instructions; only append the common entry once.
    entry = '\n\n' + MARK + '\n任务开始与续作先读 ' + RULE + '，执行 python3 -B issue_workflow.py list --project "实际项目名"。发现问题、修复和重验时主动更新记录；不得把配置或CI通过当业务验收。\n'
    targets = ['AGENTS.md', 'CLAUDE.md', 'GEMINI.md', '.cursor/rules/rae-issues.mdc', '.agents/skills/rae-issues/SKILL.md']
    # Refuse redirected client files before touching any of them.
    for name in targets:
        p = root / name
        p.resolve().relative_to(root.resolve())
        if p.is_symlink() or any(q.is_symlink() for q in p.parents if q != root.parent):
            raise ValueError('客户端入口为符号链接，保留现场并人工核对: ' + name)
    db = connect(root)
    db.execute('CREATE TABLE IF NOT EXISTS installs (seq INTEGER PRIMARY KEY, data TEXT)')
    receipt = {'state': 'configuring', 'completed': [], 'time': time.time_ns()}
    try:
        db.execute('BEGIN IMMEDIATE')
        for name in targets:
            p = root / name
            old = p.read_text(encoding='utf8') if p.exists() else ''
            if MARK in old and entry not in old:
                raise ValueError('入口记录不完整，保留现场并核对: ' + name)
            if entry not in old:
                prefix = ''
                if name.endswith('.mdc') and not old:
                    prefix = '---\nalwaysApply: true\n---\n'
                if name.endswith('SKILL.md') and not old:
                    prefix = '---\nname: rae-issues\ndescription: Project Replicate 任务的问题登记、修复复验及续作查回。\n---\n'
                p.parent.mkdir(parents=True, exist_ok=True)
                # Append preserves user edits made after the initial read.
                with p.open('a', encoding='utf8') as handle:
                    handle.write(prefix + entry)
                if entry not in p.read_text(encoding='utf8'):
                    raise ValueError('客户端入口写后核对失败: ' + name)
            receipt['completed'].append(name)
        receipt['state'] = 'configured'
    except Exception as exc:
        receipt.update(state='partial', error=str(exc))
        db.execute('INSERT INTO installs(data) VALUES(?)', (json.dumps(receipt, ensure_ascii=False),))
        db.commit()
        raise ValueError('配置未完成，保留已有入口和本机安装记录，修复后重跑setup: ' + str(exc)) from exc
    else:
        db.execute('INSERT INTO installs(data) VALUES(?)', (json.dumps(receipt, ensure_ascii=False),))
        db.commit()
    finally:
        db.close()
    return {'configured': targets, 'actual_client_loading': '未验证，须各客户端新会话实测', 'storage': '.local/issue-workflow/issues.db', 'background': False}


def share(root, issue, kind, summary, public_project=None):
    """Export an intentionally selected public summary, never raw local notes."""
    if kind not in ('体系问题', '复刻问题') or not summary.strip():
        raise ValueError('需要问题类别及已核对可公开的摘要')
    if kind == '复刻问题':
        if not public_project or public_project != public_project.strip() or public_project in ('.', '..') or any(c in public_project for c in '/\\') or any(ord(c) < 32 for c in public_project):
            raise ValueError('复刻问题需要明确的单层公开项目名；不从本机项目名自动推断')
    elif public_project is not None:
        raise ValueError('体系问题不使用公开项目名')
    with connect(root) as db:
        rows = [json.loads(x[0]) for x in db.execute('SELECT data FROM events WHERE issue=? ORDER BY revision', (issue,))]
    if not rows:
        raise ValueError('问题不存在')
    import re
    if not re.fullmatch(r'I-[0-9a-f]{12}', issue):
        raise ValueError('问题编号格式错误')
    row = rows[-1]
    category = root / '05 问题与改进' / kind
    project_folder = category / public_project if kind == '复刻问题' else category
    folder = project_folder / issue
    folder.resolve().relative_to(root.resolve())
    if any(p.is_symlink() for p in (root / '05 问题与改进', category, project_folder, folder)):
        raise ValueError('公开目录为符号链接')
    folder.mkdir(parents=True, exist_ok=True)
    text = '# ' + issue + '\n\n状态：' + row['state'] + ' · 版本：' + str(row['revision']) + '\n\n' + summary.strip() + '\n\n## 状态历史\n\n'
    text += '\n'.join('- revision ' + str(r['revision']) + '：' + r['state'] for r in rows) + '\n'
    path = folder / (str(row['revision']) + '.md')
    if path.exists():
        if path.is_symlink() or path.read_text(encoding='utf8') != text:
            raise ValueError('公开快照已有不同内容，保留旧件；追加本机处理记录后发布新版本')
    else:
        with path.open('x', encoding='utf8') as handle:
            handle.write(text)
    return {'path': path.relative_to(root).as_posix(), 'github': '尚未推送；AI审阅具体差异并按已有授权提交到使用者自己的仓库'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('setup')
    s = sub.add_parser('list'); s.add_argument('--project')
    s = sub.add_parser('add'); s.add_argument('--project', required=True); s.add_argument('--title', required=True); s.add_argument('--detail', required=True); s.add_argument('--evidence', action='append', default=[])
    s = sub.add_parser('update'); s.add_argument('id'); s.add_argument('--revision', type=int, required=True); s.add_argument('--state', required=True); s.add_argument('--note', required=True); s.add_argument('--evidence', action='append', default=[])
    s = sub.add_parser('share'); s.add_argument('id'); s.add_argument('--kind', choices=['体系问题', '复刻问题'], required=True); s.add_argument('--summary', required=True); s.add_argument('--public-project')
    s = sub.add_parser('history'); s.add_argument('id')
    a = p.parse_args()
    try:
        if a.command == 'setup': result = setup(ROOT)
        elif a.command == 'list': result = status(ROOT, a.project)
        elif a.command == 'share': result = share(ROOT, a.id, a.kind, a.summary, a.public_project)
        elif a.command == 'add': result = record(ROOT, a.project, a.title, a.detail, a.evidence)
        elif a.command == 'update': result = transition(ROOT, a.id, a.revision, a.state, a.note, a.evidence)
        else:
            with connect(ROOT) as db: result = [json.loads(x[0]) for x in db.execute('SELECT data FROM events WHERE issue=? ORDER BY revision', (a.id,))]
    except (OSError, ValueError, sqlite3.Error) as exc:
        p.exit(1, str(exc) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
