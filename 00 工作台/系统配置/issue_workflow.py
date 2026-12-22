"""Portable, project-local issue history. No network or credentials required."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
from urllib.parse import quote, urlsplit
import sqlite3
import time
import uuid
import os
try:
    import fcntl
except ImportError:
    fcntl = None
    import msvcrt

ROOT = Path(__file__).resolve().parents[2]
RULE = '02 应用复刻与开发/问题记录与续作.md'
MARK = '<!-- RAE issue workflow v1 -->'
LOCAL_FOLDER = Path('.local/issue-workflow')
LOCAL_INDEX = LOCAL_FOLDER / 'issue-index.json'
ISSUE_FOLDER = '问题与修复'
SYSTEM_FOLDER = Path('05 问题与改进/体系问题')
PROJECT_MARK = '关联公开项目：'
HISTORY_MARK = '\n\n## 状态历史\n\n'
ISSUE_ID = re.compile(r'I-[0-9a-f]{12}')
REVISION_FILE = re.compile(r'[1-9][0-9]*[.]md')
STATE_LABELS = {'open': '未解决', 'fixed': '已修复待复验', 'verified': '复验通过待结案', 'closed': '已解决'}


class _Connection(sqlite3.Connection):
    """One transaction per context. Release the Windows file handle even on rollback."""
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect(root):
    folder = root / LOCAL_FOLDER
    base = root.resolve(strict=True)
    # Windows may retain a device prefix when a missing component appears mid-resolve.
    for part in (folder.parent, folder):
        if part.is_symlink():
            raise ValueError('记录路径为符号链接，保留现场并核对')
        part.mkdir(exist_ok=True)
        part.resolve(strict=True).relative_to(base)
    if (folder / 'issues.db').is_symlink():
        raise ValueError('记录路径为符号链接，保留现场并核对')
    db = sqlite3.connect(folder / 'issues.db', timeout=10, factory=_Connection)
    db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, issue TEXT, revision INTEGER, data TEXT, UNIQUE(issue,revision))')
    return db


def read_db(root):
    path = root / LOCAL_FOLDER / 'issues.db'
    if (root / '.local').is_symlink() or path.parent.is_symlink() or path.is_symlink():
        raise ValueError('记录路径为符号链接')
    if not path.is_file():
        raise ValueError('本机问题库不存在，状态未知；由 setup 初始化')
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10, factory=_Connection)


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
    if project is None:
        rows = db.execute('SELECT e.data FROM events e JOIN (SELECT issue, MIN(seq) first_seq, MAX(seq) last_seq FROM events GROUP BY issue) m ON e.seq=m.last_seq ORDER BY m.first_seq').fetchall()
    else:
        rows = db.execute("SELECT e.data FROM events e JOIN (SELECT issue, MIN(seq) first_seq, MAX(seq) last_seq FROM events WHERE json_extract(data,'$.project')=? GROUP BY issue) m ON e.seq=m.last_seq ORDER BY m.first_seq", (project,)).fetchall()
    return [json.loads(raw) for (raw,) in rows]


def _write_json(path, value):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('索引路径为符号链接')
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('x', encoding='utf8', newline='\n') as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def local_index(root, db=None):
    """Rebuild the ignored, local-only index from committed events."""
    if db is None:
        with connect(root) as owned:
            owned.execute('BEGIN IMMEDIATE')
            result = local_index(root, owned)
        return result
    rows = [json.loads(raw) for (raw,) in db.execute('SELECT data FROM events ORDER BY seq')]
    groups = {}
    for row in rows:
        key = row['project']
        entry = groups.setdefault(key, {}).setdefault(row['id'], {'id': row['id'], 'revisions': []})
        entry['revisions'].append({'revision': row['revision'], 'state': row['state'], 'note': row['note']})
        entry['state'] = row['state']
        entry['status_label'] = STATE_LABELS[row['state']]
        entry['revision'] = row['revision']
        entry['category'] = row.get('category', '未分类')
        entry['candidate_confirmation'] = row.get('candidate_confirmation', False)
    result = {'local_only': True, 'projects': {k: list(v.values()) for k, v in groups.items()}}
    _write_json(root / LOCAL_INDEX, result)
    return result


def registered(root, name):
    """Local classification hint only. Never authorize a project or follow its links."""
    if name in ('体系', '未知', '未分类') or not re.fullmatch(r'[A-Za-z0-9一-鿿][ A-Za-z0-9一-鿿_-]{0,70}', name) or name.endswith(' '):
        return False

    def regular(rel):
        p = root
        for part in rel.parts:
            p = p / part
            info = p.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('登记路径不可重定向')
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('登记文件缺失')
        return p

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError('目标字段重复')
        return dict(pairs)

    try:
        folder = Path('04 复刻项目总站') / name
        progress = folder / '00 项目管理/当前进度.md'
        board = regular(Path('00 工作台/README.md')).read_text(encoding='utf8')
        lines = [line for line in board.splitlines() if line.strip().casefold().startswith(f'- [{name.casefold()}]')]
        if len(lines) != 1 or not lines[0].startswith(f'- [{name}](../{quote(progress.as_posix())}) · '):
            return False
        regular(progress)
        if [p.name for p in (root / folder.parent).iterdir() if p.name.casefold() == name.casefold()] != [name]:
            return False
        target = regular(folder / '00 项目管理/执行/目标.json')
        data = json.loads(target.read_text(encoding='utf8'), object_pairs_hook=unique)
        if not isinstance(data, dict) or data.get('名称') != name or data.get('版本') != 6:
            return False
        if not all(isinstance(data.get(k), str) and data[k].strip() for k in ('请求', '链接')):
            return False
        url = urlsplit(data['链接'])
        if url.scheme == 'file':
            return not url.netloc and url.path.startswith('/')
        return (url.scheme in ('http', 'https') and bool(url.hostname) and url.username is None
                and url.password is None and url.port != 0)
    except (OSError, ValueError, RecursionError):
        return False


def append_event(root, db, row):
    db.execute('INSERT INTO events(issue,revision,data) VALUES(?,?,?)',
               (row['id'], row['revision'], json.dumps(row, ensure_ascii=False)))
    try:
        local_index(root, db)
    except (OSError, ValueError) as exc:
        raise ValueError('本机索引写入失败；事件事务未提交，先用 list 查回再决定是否重试: ' + str(exc)) from exc


def classify(root, issue, revision, category, note, files):
    if category not in ('体系问题', '复刻问题') or not note.strip() or not files:
        raise ValueError('补分类须说明类别、依据并附分类证据')
    with connect(root) as db:
        db.execute('BEGIN IMMEDIATE')
        found = db.execute('SELECT data FROM events WHERE issue=? ORDER BY seq DESC LIMIT 1', (issue,)).fetchone()
        old = json.loads(found[0]) if found else None
        if not old or old['revision'] != revision:
            raise ValueError('问题不存在或版本已变，请先查回最新记录')
        if old.get('category', '未分类') != '未分类':
            raise ValueError('只可补未分类的问题')
        if category == '复刻问题' and not registered(root, old['project']):
            raise ValueError('复刻项目登记待核')
        if (not old['evidence'] and old['state'] != 'open') or evidence(root, old['evidence']) != old['evidence']:
            raise ValueError('原业务证据待核')
        proof = evidence(root, files)
        if not proof:
            raise ValueError('缺少分类证据')
        outputs = (root / LOCAL_INDEX, root / LOCAL_FOLDER / 'issues.db')
        for name in proof.keys() | old['evidence'].keys():
            if any(path.is_file() and (root / name).samefile(path) for path in outputs):
                raise ValueError('分类不能以即将写入的问题库或索引为依据')
        row = dict(old, revision=revision+1, category=category, category_evidence=proof,
                   time=time.time_ns(), note='补分类为' + category + '，' + note.strip())
        row.pop('progress_from', None)
        append_event(root, db, row)
    return row


def freeze_evidence(root, db, row):
    """Keep explicitly selected, sanitized proof in the same local transaction."""
    if not row['evidence']:
        raise ValueError('留存须指定已脱敏的证据文件')
    db.execute('CREATE TABLE IF NOT EXISTS frozen_evidence (digest TEXT PRIMARY KEY, body BLOB NOT NULL)')
    for name, digest in row['evidence'].items():
        path = root / name
        if (path.resolve() != path or path.stat().st_nlink != 1
                or path.is_relative_to(root / LOCAL_FOLDER)
                or path.is_relative_to(root / '05 问题与改进/.local')):
            raise ValueError('请另存脱敏原件，不留存链接、问题库或索引')
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError('留存时原件已变')
        db.execute('INSERT OR IGNORE INTO frozen_evidence VALUES (?,?)', (digest, body))
        if frozen_bytes(db, digest) != body:
            raise ValueError('留存原件不符')
    row['frozen_revision'] = row['revision']


def frozen_bytes(db, digest):
    found = db.execute('SELECT body FROM frozen_evidence WHERE digest=?', (digest,)).fetchone()
    if not found or hashlib.sha256(found[0]).hexdigest() != digest:
        raise ValueError('留存原件缺失或已变')
    return found[0]


def check_history(root, db, row):
    result = {}
    for name, digest in row['evidence'].items():
        try:
            current = evidence(root, [name]) == {name: digest}
        except (OSError, ValueError):
            current = False
        saved = '未留存'
        if row.get('frozen_revision') == row['revision']:
            try:
                frozen_bytes(db, digest)
                saved = '相符'
            except (ValueError, sqlite3.Error, TypeError):
                saved = '缺失或不符'
        result[name] = dict(当前相符=current, 本修订留存=saved)
    return result


def record(root, project, title, detail, files, category=None, candidate_confirmation=False, *, freeze=False):
    if not all(x.strip() for x in (project, title, detail)):
        raise ValueError('项目、问题、影响与关闭条件不得为空')
    if category is None:
        category = '复刻问题' if registered(root, project) else '未分类'
    if category not in ('未分类', '体系问题', '复刻问题'):
        raise ValueError('问题分类无效')
    row = dict(id='I-' + uuid.uuid4().hex[:12], revision=1, project=project, title=title,
               detail=detail, state='open', note='发现', evidence=evidence(root, files), time=time.time_ns(),
               category=category, candidate_confirmation=bool(candidate_confirmation))
    with connect(root) as db:
        db.execute('BEGIN IMMEDIATE')
        row.pop('frozen_revision', None)
        if freeze:
            freeze_evidence(root, db, row)
        append_event(root, db, row)
    return row


def transition(root, issue, revision, state, note, files, *, candidate_confirmation=False, freeze=False):
    if freeze and state == 'closed':
        raise ValueError('关闭沿用复验证据，请在复验时留存')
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
        progress = old['state'] == state == 'open'
        if not progress and state not in allowed[old['state']]:
            raise ValueError('须按发现→修复→复验→关闭顺序；失败可重开')
        proof = evidence(root, files)
        if candidate_confirmation and (state == 'closed' or not proof):
            raise ValueError('后补经验须在未结、修复或复验时提供本次证据')
        if progress and not proof:
            raise ValueError('未结进度必须附本次实际文件证据')
        if state in ('fixed', 'verified') and not proof:
            raise ValueError('修复与复验必须附实际文件证据')
        if state == 'closed':
            if not old['evidence'] or evidence(root, old['evidence']) != old['evidence']:
                raise ValueError('复验证据已变，必须重开并重新复验')
            proof = old['evidence']
        row = {**old, 'revision': revision + 1, 'state': state, 'note': note, 'evidence': proof, 'time': time.time_ns()}
        if candidate_confirmation:
            row['candidate_confirmation'] = True
        row.pop('progress_from', None)
        if progress:
            row['progress_from'] = revision
        row.pop('frozen_revision', None)
        if freeze:
            freeze_evidence(root, db, row)
        append_event(root, db, row)
    return row


def status(root, project=None):
    with read_db(root) as db:
        rows = latest(db, project)
    for row in rows:
        try:
            row['evidence_current'] = evidence(root, row['evidence']) == row['evidence']
        except (OSError, ValueError):
            row['evidence_current'] = False
        row['attention'] = row['state'] != 'closed' or not row['evidence_current']
        row['status_label'] = STATE_LABELS[row['state']]
        if row['state'] == 'closed' and not row['evidence_current']:
            row['status_label'] = '已结案，复验证据待核'
        if 'category_evidence' in row:
            proof = row['category_evidence']
            try:
                row['category_evidence_current'] = bool(proof) and evidence(root, proof) == proof
            except (OSError, ValueError):
                row['category_evidence_current'] = False
            if not row['category_evidence_current']:
                row['attention'] = True
                row['category'] = '分类依据待核'
    return rows


def setup(root):
    # Preserve existing instructions; only append the common entry once.
    entry = '\n\n' + MARK + '\n任务开始与续作先读 ' + RULE + '，执行 python3 -B "00 工作台/系统配置/issue_workflow.py" list --project "实际项目名"。发现问题、修复和重验时主动更新记录；不得把配置或CI通过当业务验收。\n'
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


def public_project_folder(root, name):
    if (not isinstance(name, str) or not name or name != name.strip() or name.endswith('.')
            or any(c in name for c in '/\\<>:"|?*') or any(ord(c) < 32 for c in name)
            or name.split('.')[0].casefold() in
            {'con', 'prn', 'aux', 'nul', *(f'com{i}' for i in range(1, 10)), *(f'lpt{i}' for i in range(1, 10))}
            or name.casefold() in {'.git', '.local', 'private', 'node_modules', '__pycache__'}):
        raise ValueError('复刻问题需要明确的单层公开项目名')
    return root / '04 复刻项目总站' / name / ISSUE_FOLDER


def check_public_path(root, path):
    current = root
    for component in path.relative_to(root).parts:
        current /= component
        try:
            info = current.lstat()
        except FileNotFoundError:
            return
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError('公开路径不可重定向')
        if current != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError('公开目录路径无效')


def scan_public_snapshots(root, folder):
    snapshots = {}
    for directory in sorted(folder.iterdir()) if folder.exists() else ():
        check_public_path(root, directory)
        if directory.name in ('README.md', 'index.json') and directory.is_file():
            continue
        if not ISSUE_ID.fullmatch(directory.name) or not directory.is_dir():
            raise ValueError('公开问题目录含非规范文件')
        for path in sorted(directory.iterdir()):
            check_public_path(root, path)
            if not REVISION_FILE.fullmatch(path.name) or not path.is_file():
                raise ValueError('公开问题目录含非规范快照')
            snapshots[path.relative_to(folder).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return snapshots


def public_entries(snapshots):
    grouped = {}
    for path, digest in snapshots.items():
        issue, file = path.split('/')
        grouped.setdefault(issue, []).append({'revision': int(Path(file).stem), 'sha256': digest})
    entries = []
    for issue, revisions in sorted(grouped.items()):
        revisions.sort(key=lambda row: row['revision'])
        current = revisions[-1]
        entries.append({'id': issue, **current, 'path': f"{issue}/{current['revision']}.md",
                        'published_revisions': revisions})
    return entries


def public_system_history(root, issue):
    """Read the published state and revision history for a 05 issue by original ID."""
    if not ISSUE_ID.fullmatch(issue):
        raise ValueError('问题编号格式错误')
    folder = root / SYSTEM_FOLDER / issue
    check_public_path(root, folder)
    revisions = []
    projects = set()
    history = []
    current = 'unknown_missing_archive'
    for path in sorted(folder.iterdir(), key=lambda p: (len(p.stem), p.stem)) if folder.exists() else ():
        check_public_path(root, path)
        if not REVISION_FILE.fullmatch(path.name) or not path.is_file():
            raise ValueError('体系问题快照无效')
        raw = path.read_bytes()
        body = raw.decode('utf8').replace('\r\n', '\n')
        header, separator, recorded = body.rpartition(HISTORY_MARK)
        head = header.split('\n', 5)
        revision = int(path.stem)
        if not separator or len(head) < 4 or head[:2] != ['# ' + issue, '']:
            raise ValueError('体系问题快照缺少标题或状态历史')
        new_history = []
        for number, line in enumerate(recorded.rstrip('\n').split('\n'), 1):
            prefix = f'- revision {number}：'
            state = line.removeprefix(prefix)
            if not line.startswith(prefix) or state not in STATE_LABELS:
                raise ValueError('体系问题状态历史无效')
            new_history.append(dict(revision=number, state=state))
        current = new_history[-1]['state']
        if (len(new_history) != revision or new_history[:len(history)] != history
                or head[2] != f'状态：{current} · 版本：{revision}'):
            raise ValueError('体系问题标题、修订或状态历史不符')
        if head[3].startswith(PROJECT_MARK):
            project = head[3].removeprefix(PROJECT_MARK)
            public_project_folder(root, project)
            projects.add(project)
        elif head[3]:
            raise ValueError('体系问题公开项目字段无效')
        history = new_history
        revisions.append(dict(revision=revision, state=current, path=path.relative_to(root).as_posix(),
                              sha256=hashlib.sha256(raw).hexdigest()))
    if len(projects) > 1:
        raise ValueError('体系问题公开项目关联冲突')
    project = next(iter(projects), None)
    revision = history[-1]['revision'] if history else None
    return dict(id=issue, project=project, category='体系问题', state=current,
                status_label=STATE_LABELS.get(current, '待核'),
                revision=revision, public_revision=revision, public_revisions=revisions, history=history,
                association='public' if project else 'unverified')


def write_snapshot(root, path, text, public_project, related_project=None):
    lock = root / LOCAL_FOLDER / 'public-index.lock'
    check_public_path(root, lock)
    with lock.open('a+b') as held:
        if fcntl is not None:
            fcntl.flock(held, fcntl.LOCK_EX)
        else:
            held.seek(0)
            held.write(b'0')
            held.flush()
            held.seek(0)
            msvcrt.locking(held.fileno(), msvcrt.LK_LOCK, 1)
        check_public_path(root, path)
        body = text.encode('utf8')
        if path.exists() and (not path.is_file() or path.read_bytes() != body):
            raise ValueError('公开快照已有不同内容，保留旧件并追加新版本')
        if related_project is not None:
            previous = public_system_history(root, path.parent.name)['project']
            if previous is not None and previous != related_project:
                raise ValueError('体系问题已关联其他公开项目，保留原件并核对')
        if public_project is not None:
            index = path.parent.parent / 'index.json'
            check_public_path(root, index)
            snapshots = scan_public_snapshots(root, index.parent)
            rel = path.relative_to(index.parent).as_posix()
            if index.exists():
                data = read_public_json(index)
                # If indexing failed after writing the requested snapshot, only
                # retry that same snapshot and verify all other hashes first.
                try:
                    check_public_index(data, public_project, snapshots)
                except ValueError:
                    if rel not in snapshots:
                        raise
                    prior = {name: digest for name, digest in snapshots.items() if name != rel}
                    check_public_index(data, public_project, prior)
            elif snapshots and snapshots.keys() != {rel}:
                raise ValueError('公开索引缺失，先核对已有快照')
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as handle:
                handle.write(body)
        if public_project is not None:
            snapshots[rel] = hashlib.sha256(body).hexdigest()
            _write_json(index, {'public_project': public_project, 'issues': public_entries(snapshots)})


def share(root, issue, kind, summary, public_project=None, *, related_project=None):
    """Export only an intentionally selected public summary and state history."""
    if kind not in ('体系问题', '复刻问题') or not summary.strip():
        raise ValueError('需要问题类别及已核对可公开的摘要')
    if not ISSUE_ID.fullmatch(issue):
        raise ValueError('问题编号格式错误')
    if kind == '复刻问题':
        if related_project is not None:
            raise ValueError('复刻问题使用 --public-project 指定公开项目')
        folder = public_project_folder(root, public_project)
    else:
        if public_project is not None:
            raise ValueError('体系问题不使用公开项目名')
        if related_project is not None:
            public_project_folder(root, related_project)
        folder = root / SYSTEM_FOLDER
    with read_db(root) as db:
        rows = [json.loads(x[0]) for x in db.execute('SELECT data FROM events WHERE issue=? ORDER BY revision', (issue,))]
    if not rows:
        raise ValueError('问题不存在')
    row = rows[-1]
    if row.get('category', '未分类') != kind:
        raise ValueError('公开类别与本机登记不符，先核实原号及分类')
    header = f"# {issue}\n\n状态：{row['state']} · 版本：{row['revision']}"
    if related_project is not None:
        header += '\n' + PROJECT_MARK + related_project
    text = header + '\n\n' + summary.strip() + HISTORY_MARK
    text += '\n'.join('- revision ' + str(r['revision']) + '：' + r['state'] for r in rows) + '\n'
    path = folder / issue / (str(row['revision']) + '.md')
    write_snapshot(root, path, text, public_project, related_project)
    return {'path': path.relative_to(root).as_posix(), 'github': '尚未推送；AI审阅具体差异并按已有授权提交到使用者自己的仓库'}


def read_public_json(path):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError('公开索引含重复字段')
        return data

    return json.loads(path.read_text(encoding='utf8'), object_pairs_hook=unique)


def public_list(root, public_project):
    folder = public_project_folder(root, public_project)
    path = folder / 'index.json'
    check_public_path(root, path)
    legacy_base = root / '05 问题与改进' / '复刻问题'
    legacy_paths = []
    for legacy in (legacy_base / (public_project + '.md'), legacy_base / public_project):
        check_public_path(root, legacy)
        if legacy.exists():
            legacy_paths.append(legacy.relative_to(root).as_posix())
    snapshots = scan_public_snapshots(root, folder)
    result = {'public_project': public_project, 'legacy_paths': legacy_paths}
    if legacy_paths and legacy_paths[0].endswith('.md'):
        result['legacy'] = Path(legacy_paths[0]).name
    if not path.exists():
        state = 'unknown_missing_index' if legacy_paths or snapshots else 'empty'
        return {**result, 'state': state, 'issues': []}
    check_public_index(read_public_json(path), public_project, snapshots)
    return {**result, 'state': 'indexed', 'issues': public_entries(snapshots)}


def check_public_index(data, public_project, snapshots):
    """Compare the index with the actual public snapshots, never the private issue DB."""
    if not isinstance(data, dict) or data.get('public_project') != public_project or not isinstance(data.get('issues'), list):
        raise ValueError('公开索引与项目不符')
    seen = set()
    listed = {}
    for item in data['issues']:
        if not isinstance(item, dict):
            raise ValueError('公开索引条目无效')
        key, latest = item.get('id'), item.get('revision')
        if not isinstance(key, str) or not re.fullmatch(r'I-[0-9a-f]{12}', key) or key in seen or type(latest) is not int or latest < 1:
            raise ValueError('公开索引编号或修订无效')
        seen.add(key)
        path = f'{key}/{latest}.md'
        if item.get('path') != path or path not in snapshots or snapshots[path] != item.get('sha256'):
            raise ValueError('公开索引快照缺失或摘要不符，需复核')
        revisions = item.get('published_revisions', [item])
        if not isinstance(revisions, list):
            raise ValueError('公开历史修订无效')
        for revision in revisions:
            number = revision.get('revision') if isinstance(revision, dict) else None
            if type(number) is not int or not 1 <= number <= latest:
                raise ValueError('公开历史修订无效')
            name = f'{key}/{number}.md'
            if name in listed or name not in snapshots or snapshots[name] != revision.get('sha256'):
                raise ValueError('公开历史快照重复、缺失或摘要不符，需复核')
            listed[name] = snapshots[name]
        if path not in listed:
            raise ValueError('公开历史缺少当前修订')
    if listed != snapshots:
        raise ValueError('公开索引未覆盖全部已公开快照，需复核')



def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('setup')
    s = sub.add_parser('list'); s.add_argument('--project')
    s = sub.add_parser('add'); s.add_argument('--project', required=True); s.add_argument('--title', required=True); s.add_argument('--detail', required=True); s.add_argument('--evidence', action='append', default=[]); s.add_argument('--category', choices=['未分类', '体系问题', '复刻问题']); s.add_argument('--candidate-confirmation', action='store_true')
    s.add_argument('--freeze', action='store_true', help='本机留存本次已脱敏附件')
    s = sub.add_parser('update'); s.add_argument('id'); s.add_argument('--revision', type=int, required=True); s.add_argument('--state', required=True); s.add_argument('--note', required=True); s.add_argument('--evidence', action='append', default=[])
    s.add_argument('--candidate-confirmation', action='store_true')
    s.add_argument('--freeze', action='store_true', help='本机留存本次已脱敏附件')
    s = sub.add_parser('classify', help='仅追加未分类问题的归类依据，不改变业务状态')
    s.add_argument('id')
    s.add_argument('--revision', type=int, required=True)
    s.add_argument('--category', choices=['体系问题', '复刻问题'], required=True)
    s.add_argument('--note', required=True)
    s.add_argument('--evidence', action='append', required=True)
    s = sub.add_parser('share'); s.add_argument('id'); s.add_argument('--kind', choices=['体系问题', '复刻问题'], required=True); s.add_argument('--summary', required=True); s.add_argument('--public-project')
    s.add_argument('--related-project', help='体系问题已审阅可公开的项目名，不从本机账推断')
    s = sub.add_parser('public-system-history'); s.add_argument('id')
    s = sub.add_parser('history'); s.add_argument('id')
    s.add_argument('--check', action='store_true', help='逐修订核对当前文件与留存附件')
    s = sub.add_parser('public-list'); s.add_argument('--public-project', required=True)
    sub.add_parser('reindex')
    a = p.parse_args()
    try:
        if a.command == 'setup': result = setup(ROOT)
        elif a.command == 'list': result = status(ROOT, a.project)
        elif a.command == 'share':
            result = share(ROOT, a.id, a.kind, a.summary, a.public_project, related_project=a.related_project)
        elif a.command == 'public-system-history': result = public_system_history(ROOT, a.id)
        elif a.command == 'public-list': result = public_list(ROOT, a.public_project)
        elif a.command == 'reindex': result = local_index(ROOT)
        elif a.command == 'add': result = record(ROOT, a.project, a.title, a.detail, a.evidence, a.category, a.candidate_confirmation, freeze=a.freeze)
        elif a.command == 'classify': result = classify(ROOT, a.id, a.revision, a.category, a.note, a.evidence)
        elif a.command == 'update': result = transition(ROOT, a.id, a.revision, a.state, a.note, a.evidence, candidate_confirmation=a.candidate_confirmation, freeze=a.freeze)
        else:
            with read_db(ROOT) as db:
                result = [json.loads(x[0]) for x in db.execute('SELECT data FROM events WHERE issue=? ORDER BY revision', (a.id,))]
                if a.check:
                    for row in result:
                        row['附件核对'] = check_history(ROOT, db, row)
    except (OSError, ValueError, sqlite3.Error) as exc:
        p.exit(1, str(exc) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
