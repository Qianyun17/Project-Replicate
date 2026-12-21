"""Optional, host-authenticated observations. No authority or UI verdict is derived here."""
import re

from stage import require


def fields(row, names):
    require(type(row) is dict and set(row) == set(names.split()), "保持不变的依据缺项或格式待核")


def declaration(files, lock, spec):
    import verified as v
    require(v.kind(files) == '网页' and lock['case'] == '正常', '仅网页正常动作可预先声明保持不变')
    fields(spec, 'mode trigger targets raw state reopen basis')
    samples = v.read(files, v.card(2))['功能'][lock['feature']]['样本']
    sample, reopened = samples['正常'], samples['保存重开']
    require(reopened.get('依据等级') == '实测' and reopened.get('预期') == spec.get('reopen'),
            '重开与原实测样本不符')
    fields(spec['targets'], 'original execution')
    fields(spec['state'], 'result hidden stored')
    require(spec['mode'] in ('enter', 'disabled') and type(spec['raw']) is str
            and all(type(x) is str and x.strip() for x in (
                spec['trigger'], spec['reopen'], *spec['targets'].values(), *spec['state'].values()))
            and type(spec['basis']) is str and re.fullmatch('[0-9a-f]{64}', spec['basis']),
            '须锁定原版依据、原值、目标、起点及重开')
    require(sample.get('依据等级') == '实测' and sample.get('触发') == spec['trigger']
            and sample['输入'] == lock['input'] and sample['预期'] == lock['expected'] == spec['state']['result'],
            '保持不变声明与原正常样本不符')


def check(spec, role, data):
    """Only after the host verified raw observation provenance and completeness."""
    trace = data['trace']
    fields(trace, 'actual omitted')
    target = spec['targets'][role]
    keyboard = spec['mode'] == 'enter'
    last = data['started']
    require(type(last) is int and type(data['ended']) is int, '运行时点待核')
    for arm in ('actual', 'omitted'):
        run = trace[arm]
        fields(run, 'instance points')
        require(type(run['instance']) is str and run['instance'].strip(), '缺独立场次')
        points = run['points']
        require(type(points) is list and len(points) >= 3, '缺少双臂完整轨迹')
        events = []
        for i, row in enumerate(points):
            require(type(row) is dict and type(row.get('at')) is int
                    and last < row['at'] < data['ended'], '轨迹时点待核')
            last = row['at']
            if i == len(points)-1:
                fields(row, 'at kind result')
                require(row['kind'] == 'reopen' and row['result'] == spec['reopen'], '重开不符')
                continue
            observation = i in (0, len(points)-2)
            fields(row, 'at kind target raw state disabled focus' + ('' if observation else ' trusted key'))
            require(row['target'] == target, '操作未命中预锁控件，核误点或焦点')
            require(row['raw'] == spec['raw'] and row['state'] == spec['state']
                    and row['disabled'] is (not keyboard)
                    and type(row['focus']) is str and (not keyboard or row['focus'] == target),
                    '原值、焦点、禁用、起点或中途状态不符')
            if observation:
                require(row['kind'] == ('before' if i == 0 else 'after'), '取样边界待核')
            else:
                require(row['trusted'] is True, '缺原生事件依据')
                events.append((row['kind'], row['key']))
        if arm == 'omitted':
            require(not events, '省略臂仍有操作')
        elif keyboard:
            down, up = ('keydown', 'Enter'), ('keyup', 'Enter')
            require(events in ([down, up], [down, ('change', ''), up]), '缺一次完整 Enter 或存在其他操作')
        else:
            require(events == [('pointerdown', 'primary'), ('pointerup', 'primary')],
                    '禁用指针尝试缺失或发生额外激活')
    return [trace[k]['instance'] for k in ('actual', 'omitted')]


def projection(events, report):
    if report.get('独核记录状态') != '本轮已读取' or report.get('停撤待核') or report['有效阶段'] < 5:
        return {}
    current = {}
    for event in events:
        if event['kind'] != 'lock' or 'neutral' not in event:
            continue
        key = event['feature']
        row = report['逐项独审'].get(key, {}).get('当前', {}).get('正常', {})
        if row.get('锁') == event['id'] and row.get('判定') == '实测':
            current[key] = ('Enter 已送达' if event['neutral']['mode'] == 'enter'
                            else '禁用指针已命中，未激活')
    return current
