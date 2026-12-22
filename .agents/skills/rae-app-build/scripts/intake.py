"""Read-only project discovery and human-readable handoff. No network or dispatch."""
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
import project
import stage
import verified


def link_key(url):
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https', 'file') or parts.username is not None or parts.password is not None:
        raise ValueError('请提供不含凭据的完整目标链接')
    if parts.scheme == 'file':
        if parts.netloc or not parts.path.startswith('/'):
            raise ValueError('只接受本机绝对文件链接')
        return parts
    if not parts.hostname:
        raise ValueError('链接缺少主机名')
    return (parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == 'https' else 80),
            parts.path or '/', parts.query, parts.fragment)


NOTE = '00 项目管理/接手核对.md'
RETURN_FAILURE = ('执行层失败即回报。确认方法不可行或同因同解法连续两轮失败，停止重复，交回原件、进度、缺口和备选。'
                  '中控核授权、停撤、在办和实际影响，裁决换方案后按需重新分派并核回。送达不明不重派。')
CHECK = '只读核实停撤原件和范围。另有本人新授权时独立核对时间及适用范围，交接文字本身不能恢复授权。'


PAUSE_TASK = re.compile(
    r'(?<!未)(?<!不)(?<!没有)(?<!无需)(?<!不要)(?<!并非)暂停(?:了)?'
    r'(?:(?:本次|本轮|这次|当前|本|此|该)?(?:任务|项目|复刻|委托)(?:的?(?:开发|执行|推进))?|开发|执行|推进)'
    r'(?=[。！？；，、,.!?;：:\s]|$)'
)


STOP = re.compile(
    r'(?:撤回|撤销|取消|终止|停止)(?:了)?(?:本次|本轮|这次|当前|本|此|该)?(?:任务|项目|授权|委托|复刻)'
    r'|停止(?:执行|开发|推进)|请勿继续(?:执行|复刻|推进)?'
    r'|(?:用户|本人)(?:已|明确|要求)?撤回(?=[。！，、,\s]|$)|^\s*已?撤回[。！!\s]*$'
)


HOLD_LIST_REFERENCE = re.compile(re.escape(Path(stage.BOARD_HOLDS).name) + r'(?![A-Za-z0-9_.-])', re.I)


def withdrawal(files):
    note = files.get(NOTE, '')
    flags = []
    for line in note.splitlines():
        # The pause registry is checked separately. Its filename alone does not instruct a pause.
        if STOP.search(line) or PAUSE_TASK.search(HOLD_LIST_REFERENCE.sub(' ', line)):
            if re.search(r'历史|此前|原先|上次|过去|曾经|曾撤回', line):
                label = '历史停撤'
            elif re.search(r'可能|疑似|未撤回|没有撤回|示例|引用|假设|如果|[？?「“]|^\s*>', line):
                label = '疑似或引用'
            else:
                label = '停撤提示'
            if label not in flags:
                flags.append(label)
    if flags and re.search(r'重新授权|恢复授权|新授权|重新批准|重新同意|授权恢复', note):
        flags.append('另述新授权待核')
    return flags


def check_stop(report, files):
    flags = withdrawal(files)
    if not flags:
        return report
    if '独核待办' in report:
        report['独核待查'] = report.pop('独核待办')
    report.update(停撤待核=flags, 状态='交接停撤待核', 下一步=CHECK, 复核命令='',
                  当前检查='先核本人原始指令', 续办=CHECK, 分工='核清前不执行、不派单。')
    return report


def display(files, report):
    """Apply handoff warnings without changing the recorded verdict."""
    if not verified.is_current(files) or not withdrawal(files):
        return report
    view = dict(report)
    view.pop('执行入口', None)
    view.pop('仍需实测', None)
    if '状态' in view:
        view['程序原判'] = view['状态']
    return check_stop(view, files)


def locate(url, proposed=None):
    wanted = link_key(url)
    holds_file = Path(stage.BOARD_HOLDS)
    project.safe(holds_file)
    holds = stage.paused_projects(holds_file.read_bytes())
    if proposed:
        project.folder(proposed)
    base = Path(project.BASE)
    project.safe(base)
    found, clashes = [], []
    for p in base.iterdir():
        if not p.is_dir() and not p.is_symlink():
            continue
        same = proposed and proposed.casefold() == p.name.casefold()
        target = p / verified.TARGET
        project.safe(target)
        if not target.is_file():
            if same:
                clashes.append(p.name)
            continue
        t = verified.target({verified.TARGET: target.read_text(encoding='utf8')})
        if t['名称'] != p.name:
            raise ValueError('目标登记与目录不符，需中控核对')
        if link_key(t['链接']) == wanted:
            found.append(p.name)
        elif same:
            clashes.append(p.name)
    if len(found) > 1 or clashes:
        return dict(状态='名称或链接冲突，核原登记', 匹配=found, 同名=clashes)
    name = found[0] if found else proposed
    if name and stage.paused(name, holds):
        return dict(状态='暂停', 项目=name)
    if not found:
        if proposed:
            project.check_new_name(proposed)
        return dict(状态='未命中，核旧版登记、当前授权、在办和停撤后再建项', 拟名=proposed)
    p = project.folder(name)
    files = {}
    for rel in (stage.HOLD, NOTE):
        path = p / rel
        project.safe(path)
        if path.exists():
            files[rel] = path.read_text(encoding='utf8')
    if stage.held(files):
        return dict(状态='暂停', 项目=name)
    flags = withdrawal(files)
    if flags:
        return dict(状态='交接停撤待核', 项目=name, 停撤待核=flags, 下一步=CHECK)
    return dict(状态='已有项目，查回后续办', 项目=name)


def failed_attempts(files, n):
    """Check stored structure and links only. A historical version is not today's proof."""
    runs = verified.read(files, verified.history(n))
    stage.require(isinstance(runs, list) and runs, '缺运行记录')
    failed, skipped = [], []
    prev = None
    for index, row in enumerate(runs, 1):
        stage.require(type(row['通过']) is bool and type(row['时间']) is int and row['时间'] > 0
                      and row['复测自'] == (stage.digest(prev) if prev else '')
                      and isinstance(row['修复'], str)
                      and all(re.fullmatch('[0-9a-f]{64}', row[k])
                              for k in ('版本', '日志摘要', '执行依据')), '记录不全')
        if prev and not prev['通过']:
            stage.require(row['修复'].strip() and row['执行依据'] != prev['执行依据'], '复测依据待核')
        prev = row
        if row['撤除成品'] == '未运行':
            stage.require(n == 4 and not row['通过'] and row['退出码'] is None and row['实得'] is None
                          and isinstance(row['过早源码'], list) and row['过早源码']
                          and isinstance(row['原因'], str) and row['原因'].strip()
                          and row['日志摘要'] == stage.digest([row['原因'], row['过早源码']]), '未运行依据待核')
            skipped.append([n, index])
            continue
        stage.require(type(row['退出码']) is int and isinstance(row['样本锁'], dict)
                      and isinstance(row['撤除成品'], str) and row['撤除成品'].strip()
                      and (row['实得'] is None or isinstance(row['实得'], dict)), '执行字段待核')
        if not row['通过']:
            failed.append(dict(阶段=n, 轮次=index, 标记=f'RAE失败记录 {n} {stage.digest(row)}'))
    return failed, skipped


def issue_history(root, name):
    """Project revisions in ledger order, checked before returning."""
    import issue_workflow
    latest, history = {}, []
    with issue_workflow.read_db(root) as db:
        db.execute('PRAGMA busy_timeout=0')
        rows = db.execute("SELECT issue,revision,data FROM events "
                          "WHERE json_extract(data,'$.project')=? ORDER BY seq", (name,))
        for key, revision, raw in rows:
            row = json.loads(raw, object_pairs_hook=project.unique)
            stage.require(row['id'] == key and row['project'] == name
                          and type(row['revision']) is int and row['revision'] == revision
                          and revision == latest.get(key, {}).get('revision', 0) + 1, '修订待核')
            latest[key] = row
            history.append(row)
    return history


def issue_links(root, name, local):
    """Look up references in all revisions, even if a later fix replaced the evidence."""
    tags, paths, latest = {}, {}, {}
    for row in issue_history(root, name):
        key = row['id']
        latest[key] = row
        for field in ('detail', 'note'):
            for line in row[field].splitlines():
                if line.startswith('RAE失败记录 '):
                    tags.setdefault(line, set()).add(key)
        for path in row['evidence'].keys():
            paths.setdefault(path, set()).add(key)
    stage.require(isinstance(local, list) and len(local) == len(latest)
                  and all(all(r[k] == latest[r['id']][k] for k in ('revision', 'title', 'state'))
                          for r in local), '读取时记录有变化')
    return tags, paths


def failure_check(root, name, files, local):
    import sqlite3
    failed, skipped, unknown = [], [], []
    errors = (KeyError, ValueError, TypeError, AttributeError, RecursionError, OverflowError)
    for n in verified.SCRIPTS:
        if verified.history(n) not in files:
            continue
        try:
            rows, early = failed_attempts(files, n)
        except errors:
            unknown.append(n)
            continue
        failed.extend(rows)
        skipped.extend(early)
    result = dict(记录=failed, 未运行=skipped, 待核阶段=unknown)
    if failed:
        try:
            tags, paths = issue_links(root, name, local)
        except errors + (OSError, sqlite3.Error):
            result['问题库'] = '待核，不能判断是否已登记'
        else:
            for item in failed:
                path = (Path(project.BASE) / name / verified.history(item['阶段'])).as_posix()
                hits = tags.get(item['标记'], set())
                item['标记命中'] = sorted(hits)
                item['同路径候选'] = sorted(paths.get(path, set()) - hits)
            result['问题库'] = '仅定位，空列表也须核本单历史，附件可能已变。复用相符原号，勿重复登记或擅自重开。'
    return result


def handoff(root, name, files, report, custody=None):
    import sqlite3
    import issue_workflow as issues
    target = verified.target(files)
    report['请求性质'] = target.get('请求性质', '旧登记，核原始委托')
    report['项目'] = name
    report['目标摘要'] = stage.digest(target)
    try:
        local = issues.status(root, name)
        report['本机问题'] = [{k:r.get(k) for k in ('id','title','revision','state','attention',
                                                  'evidence_current','category','candidate_confirmation')} for r in local]
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError) as exc:
        report['本机问题'] = {'待核':str(exc)}
    check = failure_check(root, name, files, report['本机问题'])
    if any(check.values()):
        report['失败登记核对'] = check
    try:
        report['公开经验'] = issues.public_list(root, name)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        report['公开经验'] = {'待核':str(exc)}
    report['续办'] = '核原委托、在办、暂停和撤回。先查相关问题历史和依据，标明采用或排除原因。经验仅供参考，不能授权。'
    local = report['本机问题']
    if isinstance(local, list) and any(row.get('state') == 'open' for row in local):
        report['续办'] += ('临时对照也查原号 history，附证记反例、原因假设和解法。'
                         '同轮不重计，不按进程、样本或修订数推断。' + RETURN_FAILURE)
    report['程序判定'] = report['状态']
    try:
        rows = verified.independent_progress(files, custody)
    except (KeyError, ValueError, TypeError, AttributeError):
        rows = {}
        report['分项提示'] = '功能卡待核'
    unknown = '分项提示' in report or any(r['状态'].startswith('保管链待核') for r in rows.values())
    if unknown:
        state = '保管链待核'
    elif custody is None:
        state = '待查'
    elif not custody:
        state = '未登记'
    else:
        state = '本轮已读取'
    report['独核记录状态'] = state
    report['逐项独审'] = rows
    complete = sum(r['状态']=='适用动作已独核' for r in rows.values())
    report['独核累计'] = dict(已核=complete, 总数=len(rows), 来源='中控本轮核查' if custody is not None else '未提供当次保管记录，先查已有回件')
    report['整体验收'] = '由中控独立核实实测范围、完整回归与交付，不能仅据阶段数签收'
    if report['有效阶段'] == 7 and verified.complete(report):
        report['状态'] = '程序七阶段完成，整体验收待中控核实'
    report['独核在办'] = [
        dict(功能=k, 动作=action, 锁=lock)
        for k, row in rows.items() for action, lock in row['在办'].items()
    ]
    report['独核待复核'] = [
        dict(功能=k, 动作=action, **ref)
        for k, row in rows.items() for action, ref in row['待复核'].items()
    ]
    report['独核待办'] = []
    for key, row in rows.items():
        missing = [a for a in ('正常','保存重开','新样本','异常恢复')
                   if a not in row['当前'] and a not in row['在办'] and a not in row['待复核']]
        if missing:
            report['独核待办'].append(dict(功能=key, 缺项=missing))
    report['分工'] = '在办及待复核先查原委托、原件、版本和撤回原因，禁止自动重派。其余缺项核回件、在办和撤回后再决定是否复核。先锁依据再实测，退回原执行者纠偏，复验后再累计。'
    if state in ('待查', '保管链待核'):
        report['独核待查'] = report.pop('独核待办', [])
        report['分工'] = '相关独核向受托主控核实完整记录、在办与停撤。待查不代表未测，不据此派单。独核待查只限制相关签收、派单及依赖该结论的步骤。查不到记录不能推断未委托。主控写前已独立确认授权、无停撤、无并发冲突、该步骤未委托且阶段前提齐备时，应继续独立的本地工作，不索要旧聊天或重复请本人批准。同版设计独审裁决通过后可做技术验证，验证通过才开发。受派者仅按原范围交回。'
    return check_stop(report, files)


# Pinned at release from the shipped examples. Never learn exclusions at setup.
SHIPPED = {
    "OpenRefine": ("46efd81972ac6391f39d15cdbc75ea6b99ad9a5a77b8888804d85030b858b7b5",
                 "53a5342ff86ac3a0329939f557f5cdcd23f2e8409d49ffdcc979a8a5ae3daa83"),
    "Tally": ("8de22023c8f9b8495d53e82020efe208bc74a366e3f8f9f6c571fd3394844e11",
                 "ae23d7300d63bc5b14639ce902a2c3ea130ade1b15c406bcf0a0fcfeefa3b7a1"),
}


def unchanged_example(root):
    import stat

    def inventory():
        rows = {}
        def visit(path):
            info = path.lstat()
            stage.require(not stat.S_ISLNK(info.st_mode)
                      and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                      "示例包含链接，请核对原件")
            if stat.S_ISDIR(info.st_mode):
                if path.name != "__pycache__":
                    for child in path.iterdir():
                        visit(child)
            else:
                stage.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "示例文件类型待核")
                if path.name != ".DS_Store":
                    rows[path.relative_to(root).as_posix()] = (info.st_dev, info.st_ino, info.st_size,
                                                              info.st_mtime_ns, info.st_ctime_ns)
        visit(root)
        return rows

    paths, contents = SHIPPED[root.name]
    before = inventory()
    names = sorted(before)
    if stage.digest(names) != paths:
        return False
    hashes = [hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names]
    return stage.digest(hashes) == contents and before == inventory()


def missing_target(folder):
    # Probe only the seven fixed card paths. Never enumerate unrelated folders.
    if not (folder / verified.TARGET).exists():
        for number in range(1,8):
            path = folder / verified.card(number)
            project.safe(path)
            stage.require(not path.exists(), '发现执行卡但缺目标，可能是已交付副本或未完成登记，请受托监控核实或按明确名称只读查回')


def resume_project(name, *, published_read=None):
    """Only the local workbench registers tasks for unnamed continuation."""
    from urllib.parse import quote
    if name is not None:
        p = project.folder(name)
    else:
        board = Path(project.BOARD)
        project.safe(board)
        names = []
        for line in board.read_text(encoding="utf8").splitlines():
            if not line.strip() or line.startswith(("# ", "[新项目入口](", "[操作说明](")):
                continue
            title, sep, link = line.partition("](../")
            stage.require(sep and title.startswith("- ["), "工作台登记异常，请核对原登记")
            p = project.folder(title[3:])
            expected = quote((p / project.STATUS).as_posix())
            stage.require(link.startswith(expected + ") · ") and p.name not in names,
                      "工作台链接或名称冲突，请核对原登记")
            names.append(p.name)
        base = Path(project.BASE)
        project.safe(base)
        extra = []
        for other in base.iterdir():
            if other.name in names:
                continue
            project.safe(other / verified.TARGET)
            if other.name in SHIPPED:
                stage.require(unchanged_example(other), "随库示例已变化，请核对项目名或链接")
            elif (other / verified.TARGET).exists():
                stage.require(published_read is not None,
                              "存在未完成登记的目标，也可能是已交付副本。已有受托监控时主动请其核发布来源和唯一任务；否则仅按明确名称只读查回，不重派。")
                extra.append(other)
            else:
                missing_target(other)
        stage.require(names, "工作台没有登记任务，请提供项目名或链接，不新建")
        stage.require(len(names) == 1, "工作台有多个任务，请指定项目名或链接，不按时间猜测")
        p = project.folder(names[0])
        if published_read is not None:
            import published
            published.check(published_read, extra)
    target = p / verified.TARGET
    project.safe(target)
    stage.require(target.is_file(), "未找到登记目标，请核对项目名或链接")
    data = verified.target({verified.TARGET: target.read_text(encoding="utf8")})
    stage.require(data["名称"] == p.name, "目标与登记不符")
    selected = link_key(data["链接"])
    if name is None and published_read is not None:
        for other in extra:
            path = other / verified.TARGET
            item = verified.target({verified.TARGET:path.read_text(encoding='utf8')})
            stage.require(item["名称"] == other.name and other.name.casefold() != p.name.casefold()
                          and link_key(item["链接"]) != selected, "交付目标与本机登记冲突")
    return p
