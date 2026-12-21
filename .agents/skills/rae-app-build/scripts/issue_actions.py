"""Record a new failed run under its existing lock. Historical actions need controller review."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time
import uuid

import intake
import issue_workflow as issues
import project
import stage
import verified


def _active(root, name, files):
    holds = root / stage.BOARD_HOLDS
    project.safe(holds)
    stage.require(not stage.paused(name, stage.paused_projects(holds.read_bytes()))
                  and not stage.held(files) and not intake.withdrawal(files), '停撤待核')
    stage.require(verified.target(files)['名称'] == name and issues.registered(root, name),
                  '项目登记待核')


def preview(root, name, files):
    """No writes. Empty candidate lists never authorize creating an issue."""
    result = {'记录': []}
    try:
        _active(root, name, files)
        local = issues.status(root, name)
        result = intake.failure_check(root, name, files, local)
        if not result['记录']:
            return result
        stage.require(not result['待核阶段'] and all('标记命中' in r for r in result['记录']),
                      '运行链或问题库待核')
        history = intake.issue_history(root, name)
        install = root / '.local/rae-setup.json'
        project.safe(install)
        stamp = stage.digest([str(root.resolve()), install.read_bytes(), name, files, history, local])
        for item in result['记录']:
            hits = item['标记命中']
            if hits:
                item['处置'] = '仅查原号历史' if len(hits) == 1 else '多个原号，待核'
            else:
                item['处置'] = '先核旧附件' if item['同路径候选'] else '主控核同单历史和差异后选择新建或续记'
                item['现场摘要'] = stamp
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error,
            OverflowError, RecursionError) as exc:
        result['待核'] = str(exc)
    return result


def _save(root, files, item):
    """Extract the original JSON object bytes, including its internal whitespace."""
    path = verified.history(item['阶段'])
    text = files[path]
    index = text.index('[')
    decoder = json.JSONDecoder(object_pairs_hook=project.unique)
    for _ in range(item['轮次']):
        start = text.index('{', index)
        row, index = decoder.raw_decode(text, start)
    key = stage.digest(row)
    stage.require(item['标记'] == f"RAE失败记录 {item['阶段']} {key}", '记录已变')
    data = text[start:index].encode()
    folder = root / '.local/issue-workflow/attempts'
    project.safe(folder)
    folder.mkdir(exist_ok=True)
    dest = folder / (key + '.json')
    project.safe(dest)
    stage.require(dest.resolve().parent == folder and folder.resolve() == folder, '证据路径变化')
    try:
        with dest.open('xb') as stream:
            stream.write(data)
    except FileExistsError:
        pass
    stage.require(dest.is_file() and dest.stat().st_nlink == 1 and dest.read_bytes() == data,
                  '同名原件不符，保留现场')
    return issues.evidence(root, [dest.relative_to(root)])


def record(root, name, mark, expected, *, title, detail, issue=None, revision=None):
    """After explicit controller review only. No lock re-entry, no text execution."""
    import rae
    stage.require(root == Path.cwd() == rae.ROOT, '须在当前安装根办理')
    folder = project.folder(name)
    stage.require(isinstance(detail, str) and detail.strip() and 'RAE失败记录' not in detail,
                  '须说明实际问题与影响，不得另带标记')
    stage.require((issue is None and revision is None and isinstance(title, str) and title.strip())
                  or (isinstance(issue, str) and type(revision) is int), '核对新问题标题或原号修订')
    _paths(root, rae)
    with rae.single_writer():
        stage.require(json.loads(rae.INSTALL.read_bytes())['方法'] == rae.release(), '安装待核')
        with _transaction(root) as db:
            files = stage.snapshot(folder)
            view = preview(root, name, files)
            stage.require('待核' not in view, view.get('待核', '现场待核'))
            matches = [r for r in view['记录'] if r['标记'] == mark]
            stage.require(len(matches) == 1, '缺唯一失败记录')
            item = matches[0]
            hits = item['标记命中']
            if hits:
                stage.require(len(hits) == 1 and issue in (None, hits[0]), '原号冲突')
                return dict(新增=False, 历史=_history(root, name, hits[0]))
            stage.require(expected and item['现场摘要'] == expected, '现场已变，重新核对')
            row = _append(root, db, name, folder, files, item, title, detail, issue, revision)
        history = _history(root, name, row['id'])
        stage.require(row in history, '登记回读待核，先查历史')
        return dict(新增=True, 历史=history)


def _paths(root, rae):
    for path in (root / '.local', root / '.local/issue-workflow', root / '05 问题与改进',
                 root / '05 问题与改进/.local'):
        project.safe(path)
        stage.require(path.resolve() == path, '本机记录路径重定向')
    project.safe(rae.INSTALL)
    stage.require(rae.INSTALL.is_file(), '先核安装')


@contextmanager
def _transaction(root):
    with issues.read_db(root) as reader:
        reader.execute('SELECT seq FROM events LIMIT 0')
    with issues.connect(root) as db:
        db.execute('BEGIN IMMEDIATE')
        yield db


def _append(root, db, name, folder, files, item, title, detail, issue, revision):
    mark = item['标记']
    text = detail.strip() + '\n' + mark
    if issue is None:
        stage.require(not item['同路径候选'], '先核旧附件与原号')
        row = dict(id='I-' + uuid.uuid4().hex[:12], revision=1, project=name,
                   title=title.strip(), detail=text, state='open', note='发现',
                   category='复刻问题', candidate_confirmation=False)
    else:
        old = _history(root, name, issue)[-1]
        stage.require(old['revision'] == revision and old['state'] == 'open'
                      and (not item['同路径候选'] or issue in item['同路径候选']),
                      '原号状态、附件或修订不符')
        row = dict(old, revision=revision+1, note=text, progress_from=revision)
    row.update(evidence=_save(root, files, item), time=time.time_ns())
    _active(root, name, files)
    stage.require(stage.digest(stage.snapshot(folder)) == stage.digest(files), '项目已变')
    issues.append_event(root, db, row)
    return row


def _history(root, name, issue):
    rows = [r for r in intake.issue_history(root, name) if r['id'] == issue]
    stage.require(rows, '本项目无此原号')
    return rows


def after_run(root, name, n, runs, record):
    """Called by installed CLI only, after writing, still under the original writer lock."""
    if record.get('通过') is not False or record.get('撤除成品') == '未运行':
        return ''
    import rae
    stage.require(root == Path.cwd() == rae.ROOT and n in verified.SCRIPTS, '本轮目录或阶段待核')
    folder = project.folder(name)
    _paths(root, rae)
    stage.require(json.loads(rae.INSTALL.read_bytes())['方法'] == rae.release(), '安装待核')
    with _transaction(root) as db:
        files = stage.snapshot(folder)
        actual = verified.read(files, verified.history(n))
        stage.require(stage.digest(actual) == stage.digest(runs + [record]), '前缀或尾项变化')
        view = preview(root, name, files)
        stage.require('待核' not in view and not view['待核阶段'], '停撤或记录待核')
        attempts = {r['轮次']: r for r in view['记录'] if r['阶段'] == n}
        number = len(actual)
        stage.require(number in attempts, '未找到本次实跑失败')
        item = attempts[number]
        hits = item['标记命中']
        stage.require(len(hits) <= 1 and not item['同路径候选'], '有旧附件或多号，需核原号')
        if hits:
            row = _history(root, name, hits[0])[-1]
            action = '原号'
        else:
            issue = revision = None
            if number - 1 in attempts:
                previous = attempts[number - 1]
                keys = previous['标记命中']
                stage.require(len(keys) == 1 and not previous['同路径候选'], '上次原号待核')
                issue = keys[0]
                old = _history(root, name, issue)[-1]
                stage.require(old['evidence'] and issues.evidence(root, old['evidence']) == old['evidence'],
                              '上次凭据待核')
                revision = old['revision']
            title = f'第{n}阶段运行检查未通过'
            detail = (f'第{number}轮检查未通过，影响本阶段验收。请项目主控核对原件、定位差异，'
                      '记录处理或替代办法，复测并独核后再关闭。轮次关联不代表原因相同。')
            row = _append(root, db, name, folder, files, item, title, detail, issue, revision)
            action = '续记' if issue else '登记'
    key = row['id']
    index = root / '05 问题与改进/.local/issue-index.json'
    project.safe(index)
    entries = json.loads(index.read_bytes(), object_pairs_hook=project.unique)['projects'][name]
    entry, = [e for e in entries if e['id'] == key]
    stage.require(_history(root, name, key)[-1] == row and entry['revision'] == row['revision']
                  and entry['state'] == row['state'], '原账或05索引变化，先查历史')
    return f"本机05已核{action} {key} 修订{row['revision']}，状态{row['state']}；不代替复验。"
