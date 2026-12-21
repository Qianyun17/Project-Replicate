"""Trusted host only. No project-supplied ids, no database access, no writes."""
from pathlib import Path
from hashlib import sha256

import intake
import project
import published
import receipt
import stage
import verified


def index(rpc, root, *, ids=None, archived=False):
    """Call only on a pre-authorized dedicated root, after checking native schema."""
    require = stage.require
    args = dict(cwd=root, useStateDbOnly=True, currentAccountOnly=True,
                archived=archived, limit=50,
                sourceKinds=['cli','vscode','appServer','subAgent','subAgentThreadSpawn','subAgentReview'])
    if ids is not None:
        require(bool(ids), '空范围')
        args['includedThreadIds'] = sorted(ids)
    rows, cursors = {}, set()
    for _ in range(20):
        page = rpc('thread/list', args.copy())
        for item in page['data']:
            key = item['id']
            require(item['cwd'] == root and key not in rows and (ids is None or key in ids),
                    '索引越界或重复')
            rows[key] = (item['createdAt'], item['updatedAt'], item.get('parentThreadId'))
        cursor = page['nextCursor']
        if cursor is None:
            return rows
        require(cursor and cursor not in cursors, '分页不完整')
        cursors.add(cursor)
        args['cursor'] = cursor
    raise ValueError('分页未完')


def locate(rpc, name, *, trusted_binding, read_release=None):
    """One acknowledged assignment. A match never grants permissions or a verdict."""
    require = stage.require
    root = str(Path.cwd())
    release = published.pin(read_release)
    p = project.folder(name)
    def check():
        b = trusted_binding()
        require(b and b['root'] == root and b['project'] == name and b['dedicated'] is True
                and b['installation'] == receipt.installation_id(), '未确认独占安装')
        directories = list(p.parent.iterdir())
        if release is not None or any(other != p and other.name in intake.SHIPPED for other in directories):
            # A sample missing its target still needs the full inventory check.
            require(intake.resume_project(None, published_read=release) == p, '工作台与受托项目不符')
        else:
            active = []
            for directory in directories:
                target = directory / verified.TARGET
                project.safe(target)
                if target.is_file():
                    active.append(directory)
                else:
                    intake.missing_target(directory)
            require(active == [p], '仅限单项目专用安装')
        project.safe(Path(stage.BOARD_HOLDS))
        require(not stage.paused(name, stage.paused_projects(Path(stage.BOARD_HOLDS).read_bytes())),
                '暂停待核')
        files = stage.snapshot(p)
        require(not stage.held(files) and not intake.withdrawal(files)
                and verified.target(files)['名称'] == name
                and stage.digest(verified.target(files)) == b['target']
                and stage.digest(files) == b['snapshot'], '目标或现场不符')
        return b
    b = check()
    stamp = stage.digest(b)
    parent, child = b['parent'], b['child']
    require(parent and child and parent != child and b['dispatch'] and b['child_turn']
            and type(b['installed_after']) is int and b['installed_after'] > 0, '委托未核')
    def inventory():
        live = index(rpc, root)
        found = live if parent in live else index(rpc, root, ids={parent}, archived=True)
        require(parent in found, '原主窗不在授权索引')
        return set(live), found[parent]

    prior = inventory()

    def read(key):
        t = rpc('thread/read', dict(threadId=key, includeTurns=True))['thread']
        require(t['cwd'] == root and t['id'] == key and (t.get('forkedFromId') is None
                or (key == child and t.get('forkedFromId') == parent)),
                '原生窗口不符')
        require(all(r.get('itemsView') == 'full' for r in t['turns']), '原生记录不完整')
        return t

    def pair():
        main = read(parent)
        require(main['createdAt'] == prior[1][0], '主窗变化')
        items = [(turn['id'],x) for turn in main['turns'] for x in turn['items']
                 if x['type']=='subAgentActivity' and x['agentThreadId']==child]
        started = [(k,x['id']) for k,x in items if x['kind']=='started']
        require(started == [(b['parent_turn'],b['dispatch'])] and items[0][1]['kind']=='started',
                '正向原生派发待核')
        require(items[-1][1]['kind']=='completed'
                and items[-1][1]['id']=='subagent-completed-'+b['child_turn'], '完成关系待核')
        require(stage.digest(check()) == stamp, '派单依据变化')
        sub = read(child)
        require(sub.get('parentThreadId') == parent and sub['turns'], '子窗来源待核')
        turn = sub['turns'][-1]
        require(turn['id']==b['child_turn'] and turn['status']=='completed' and not turn.get('error'),
                '原单不是最新已完成回合')
        seconds, millis = turn.get('startedAt'), turn.get('startedAtMs')
        if millis is not None:
            require(type(millis) is int and (seconds is None or seconds == millis // 1000),
                    '原生时间冲突')
            seconds = millis // 1000
        require(type(seconds) is int and b['installed_after'] <= sub['createdAt'] <= seconds,
                '安装代次待核')
        final, = [x for x in turn['items'] if x['type']=='agentMessage' and x.get('phase')=='final_answer']
        require(final['text'].strip() and sha256(final['text'].encode()).hexdigest()==b['final_sha256'],
                '终件摘要待核')
        return stage.digest([items,sub['createdAt'],turn])
    first = pair()
    require(first == pair() and prior == inventory() and stage.digest(check()) == stamp, '查询期间有变化')
    return dict(状态='原生回件与保管索引对应', 回合=b['child_turn'], 摘要=b['final_sha256'],
                限制='仅核关联。子窗账户归属、派发时点和当次授权由保管方另核，不派单或变更验收')


def continuation(rae, rpc, *, trusted_read, read_release=None):
    """Correlate one closed handoff with the requesting window. No write or grant.

    trusted_read independently checks the native assignment, workspace mapping,
    lifecycle, revocations and current work. It returns None on any uncertainty.
    No identity, endpoint or binding is ever accepted from the working tree.
    """
    return _continuation(rae, rpc, trusted_read, None, read_release)


def _continuation(rae, rpc, trusted_read, review, read_release):
    import time

    require = stage.require
    root = str(Path.cwd())
    release = published.pin(read_release)
    b = trusted_read()
    require(b and b['root'] == root and Path.cwd() == rae.ROOT and b['dedicated'] is True,
            '须由受托方核专用工作区')
    pin = stage.digest(b)
    parent, current = b['parent'], b['current']
    require(parent != current and all(isinstance(b[k], str) and b[k].strip() for k in (
        'parent', 'current', 'turn', 'project_id', 'order', 'scope', 'step', 'project',
        'installation', 'snapshot', 'final_sha256')), '缺本单原生委托或窗口')
    require(b['work'] in ('已交回', '在办', '待核') and b['withdrawn'] is False
            and type(b['installed_after']) is int and type(b['expires']) is int
            and 0 < b['installed_after'] < b['expires'], '停撤、时限或在办未核')
    require(b['native_project_id'] is None or isinstance(b['native_project_id'], str)
            and b['native_project_id'].strip(), '客户端项目映射未核')

    def confirm():
        require(stage.digest(trusted_read()) == pin and time.time() < b['expires']
                and receipt.installation_id() == b['installation'], '交接已过期或受托范围变化')

    def snapshot():
        confirm()
        with rae.single_writer(readonly=True):
            p = intake.resume_project(None, published_read=release)
            require(p.name == b['project'], '非本单唯一目标')
            report, _ = rae.handoff_snapshot(p, b['snapshot'])
            request = report['本单交接']['核实请求']
            return request, review(p, b) if review else None

    def inventory():
        args = dict(cwd=root, useStateDbOnly=True, currentAccountOnly=True, archived=False,
                    limit=50, sourceKinds=['cli', 'vscode', 'exec', 'appServer', 'subAgent',
                    'subAgentReview', 'subAgentCompact', 'subAgentThreadSpawn', 'subAgentOther', 'unknown'])
        settled = b.get('settled', {})
        require(type(settled) is dict and not {parent, current}.intersection(settled),
                '无关窗口登记冲突')
        archived = 'archived_parent' in b
        expected = {current}.union(settled)
        if archived:
            saved = b['archived_parent']
            require(type(saved) is dict and saved.get('id') == parent
                    and all(type(saved.get(k)) is int for k in ('createdAt', 'updatedAt'))
                    and 0 < saved['createdAt'] <= saved['updatedAt'], '原主窗归档绑定不符')
        else:
            expected.add(parent)
        rows, cursors = {}, set()

        def collect(row, allowed):
            key = row['id']
            require(key in allowed and key not in rows and row['cwd'] == root
                    and row['projectId'] == b['native_project_id'] and not row.get('parentThreadId')
                    and not row.get('forkedFromId'), '窗口冲突，先核在办')
            status = row['status']['type']
            if key != current:
                require(status in ('idle', 'notLoaded'), '窗口仍在办理或状态不明')
            if key in settled:
                closed = settled[key]
                require(closed['status'] == 'completed' and closed['busy'] is False
                        and closed['createdAt'] == row['createdAt']
                        and closed['updatedAt'] == row['updatedAt'], '旧窗变化，重核在办')
            rows[key] = (row['createdAt'], row['updatedAt'] if key != current else None, status)

        live = args.copy()
        while True:
            page = rpc('thread/list', live.copy())
            for row in page['data']:
                collect(row, expected)
            cursor = page['nextCursor']
            if cursor is None:
                break
            require(cursor and cursor not in cursors and len(rows) < len(expected), '分页未核')
            cursors.add(cursor)
            live['cursor'] = cursor
        require(set(rows) == expected, '索引未齐，先核在办')
        if archived:
            confirm()
            page = rpc('thread/list', dict(args, archived=True, includedThreadIds=[parent]))
            require(page['nextCursor'] is None and len(page['data']) == 1, '归档索引未唯一命中')
            collect(page['data'][0], {parent})
            require(rows[parent][:2] == (saved['createdAt'], saved['updatedAt']), '归档主窗已变化')
        return rows

    def terminal(rows):
        confirm()
        thread = rpc('thread/read', dict(threadId=parent, includeTurns=True))['thread']
        require(thread['id'] == parent and thread['cwd'] == root
                and thread['projectId'] == b['native_project_id']
                and not thread.get('parentThreadId') and not thread.get('forkedFromId')
                and thread['status']['type'] in ('idle', 'notLoaded')
                and thread['turns'] and thread['createdAt'] == rows[parent][0],
                '原主窗状态冲突')
        if 'archived_parent' in b:
            require(thread.get('updatedAt') == rows[parent][1], '归档主窗更新时间不符')
        turn = thread['turns'][-1]
        start, end = turn.get('startedAt'), turn.get('completedAt')
        require(turn['id'] == b['turn'] and turn['itemsView'] == 'full'
                and turn['status'] == 'completed' and not turn.get('error')
                and type(start) is int and type(end) is int
                and rows[parent][0] <= start <= end <= rows[current][0] <= time.time()
                and b['installed_after'] <= end,
                '原交接非最新完整终态或窗口时间冲突')
        final, = [item for item in turn['items'] if item['type'] == 'agentMessage'
                  and item.get('phase') == 'final_answer']
        if start <= b['installed_after']:
            setup = b.get('setup')
            require(setup and setup['verified_output'] is True and len(thread['turns']) == 1
                    and setup['installation'] == b['installation']
                    and setup['receipt'] == sha256(Path('.local/rae-setup.json').read_bytes()).hexdigest(),
                    '未核本次首次安装')
            event, = [item for item in turn['items'] if item['type'] == 'commandExecution'
                      and item['id'] == setup['id']]
            require(event['cwd'] == root and event['status'] == 'completed'
                    and type(event['exitCode']) is int and event['exitCode'] == 0
                    and sha256(event['command'].encode()).hexdigest() == setup['command_sha256']
                    and turn['items'].index(event) < turn['items'].index(final),
                    '缺本次终件前独立核实的安装成功记录')
        text = final['text']
        require(not final.get('truncated') and text.count('RAE-RESUME-1') == 1
                and text.rstrip('\r\n').splitlines()[-1] == 'RAE-RESUME-1 ' + b['snapshot']
                and sha256(text.encode()).hexdigest() == b['final_sha256'], '未核原终件或标记')
        return stage.digest(turn)

    initial = snapshot()
    rows = inventory()
    prior = terminal(rows)
    require(prior == terminal(rows) and rows == inventory() and initial == snapshot(),
            '交接期间发生变化，请复核')
    confirm()
    request, summary = initial
    if review:
        return dict(现场摘要=b['snapshot'], 已核在办状态=b['work'], **summary)
    return dict(核实请求=request, 范围=b['scope'], 已核在办状态=b['work'],
                本步=b['step'] if b['work'] == '已交回' else '先核该步原委托，禁止重派',
                限制='只核交接关联，不授权写入、签收或派发。原生监控回传前另核最新授权、在办及停撤。')


def _orders(events, orders):
    """Compare every lock with the host's independently held dispatch map."""
    require = stage.require
    require(type(orders) is dict, '缺派单清单')
    seen, roles = set(), {}
    for event in events:
        if event['kind'] != 'lock':
            continue
        key = event['id']
        actors = orders.get(key)
        require(key not in seen and type(actors) is dict and set(actors) == {'dispatch','operator','reviewer'}
                and all(type(v) is str and v.strip() for v in actors.values())
                and actors['operator'] != actors['reviewer'] == event['reviewer']
                and all(event['authority'][k] == v for k, v in actors.items()), '派单或角色不符')
        seen.add(key)
        require(roles.setdefault(actors['dispatch'], actors) == actors, '同一派单角色冲突')
    require(seen == set(orders), '派单范围不符')
    return len(roles)


def _summary(report):
    import re
    require = stage.require
    state = report['独核记录状态']
    program = report['程序判定']
    require(state in ('本轮已读取', '未登记', '保管链待核') and program in (
        '执行中', '部分通过，界面对照未完成', '部分通过，原版未完整实测',
        '部分通过，范围尚未核清', '约定样本对照与交付通过'), '未知状态')
    rows = {}
    for key, row in report['逐项独审'].items():
        require(re.fullmatch(r'F[0-9]{3,}', key), '功能编号待核')
        label = row['状态']
        if label.startswith('保管链待核'):
            label = '保管链待核'
        require(label in ('适用动作已独核','部分已独核','待独审','保管链待核'), '未知分项状态')
        rows[key] = dict(状态=label, 在办=len(row['在办']), 待复核=len(row['待复核']),
                         实测=sum(x['判定']=='实测' for x in row['当前'].values()),
                         不适用=sum(x['判定']=='不适用' for x in row['当前'].values()))
    return dict(有效阶段=report['有效阶段'], 程序判定=program, 独核记录状态=state,
                已核=report['独核累计']['已核'], 总数=len(rows), 分项=rows,
                适用动作验收='适用动作验收' in report,
                限制='仅本次受托查询，未登记不代表未测，不授权推进、重派或签收')


def _assignments(events, report):
    """Opaque positions in this verified journal only, never caller credentials."""
    if report['独核记录状态'] == '保管链待核':
        return None
    dispatches, people, locks = {}, {}, {}
    for event in events:
        if event['kind'] != 'lock':
            continue
        owner = event['authority']
        refs = dict(委托=dispatches.setdefault(owner['dispatch'], len(dispatches) + 1),
                    执行=people.setdefault(owner['operator'], len(people) + 1),
                    独审=people.setdefault(owner['reviewer'], len(people) + 1))
        locks[event['id']] = event['feature'], event['case'], refs
    result = {}
    for feature, row in report['逐项独审'].items():
        actions = {}
        for state in ('当前', '在办', '待复核'):
            for action, value in row[state].items():
                key = value if state == '在办' else value['锁']
                target, case, refs = locks[key]
                stage.require((target, case) == (feature, action) and action not in actions
                              and case in ('正常', '保存重开', '异常恢复', '新样本'), '委托对应待核')
                actions[action] = dict(状态=state, **refs)
        if actions:
            result[feature] = actions
    return result


def reviewed_continuation(rae, rpc, *, trusted_read, batch, head, current_grant, no_trigger=None, read_release=None):
    """Trusted host only. Bind the native record to a separately authorized status query."""
    import time
    require = stage.require

    def checked():
        b = trusted_read()
        require(b and b.get('head') == head and b.get('grant') and time.time() < b['expires']
                and current_grant() == b['grant'], '缺本次受托交接或查账授权')
        return b

    def review(p, b):
        require(batch.rae is rae and batch.p == p and batch.binding['installation'] == b['installation'],
                '非本单安装')
        events = batch.ledger()
        require(stage.digest(events) == head, '账头不符')
        count = _orders(events, b.get('orders'))
        files = batch.snapshot()
        method = batch.binding['method']
        reader = batch.reader(head, current_grant=current_grant, no_trigger=no_trigger)
        report, _ = rae.reviewed_status(p, method, reader)
        require(files == batch.snapshot() and
                rae.handoff_stamp(p, b['installation'], method, files, report) == b['snapshot'],
                '受托状态与原交接不符')
        return dict(派单数=count, **_summary(report), 动作归属=_assignments(events, report),
                    序号说明='仅供保管方按本账锁首次出现顺序回查。委托单列，执行与独审共用人员序号。未列不代表未派。')

    try:
        initial = stage.digest(checked())

        def guarded(method, args):
            require(stage.digest(checked()) == initial and stage.digest(batch.ledger()) == head,
                    '授权或保管账变化')
            return rpc(method, args)

        result = _continuation(rae, guarded, checked, review, read_release)
        require(stage.digest(batch.ledger()) == head and stage.digest(checked()) == initial, '查回失效')
        return result
    except (ValueError, KeyError, TypeError, AttributeError, OSError, IndexError, RuntimeError):
        raise ValueError('受托交接或独核待核，不沿用、不重派') from None
