"""Pure data for controller-selected, synthetic, argv-only independent samples."""
import json

from stage import require


def _args(value):
    return type(value) is list and all(type(x) is str and '\0' not in x
                                       and len(x.encode()) <= 32768 for x in value)


def _sized(size, wide):
    n, remainder = divmod(size, 3 if wide else 1)
    return ('界' if wide else 'a') * n + 'b' * remainder


def cases(samples, *, prefix, batch, paths, limits, combinations):
    """Lengths refer to UTF-8 bytes. Prefix and complete extra vectors come from custody."""
    require(_args(prefix) and type(batch) is type(paths) is bool
            and type(limits) is list and 0 < len(limits) <= 12
            and all(type(n) is int and 4 <= n <= 16384 for n in limits)
            and len(set(limits)) == len(limits)
            and type(combinations) is list and len(combinations) <= 32
            and all(_args(a) for a in combinations), '须指定获准的合成参数及 UTF-8 边界')
    seen = set()
    for sample in samples.values():
        text = sample['输入']
        try:
            old = json.loads(text)
        except (ValueError, TypeError):
            old = text
        if type(old) is list and len(old) == 3 and _args(old[0]):
            require(old[1:] == [{}, ''], '存在文件或标准输入，不能使用纯参数边界组')
            old = old[0]
        if _args(old):
            seen.add(tuple(old))
        if type(text) is str:
            seen.add((text,))
    rows = []

    def add(tag, values):
        key = tuple(values)
        if key not in seen:
            seen.add(key)
            rows.append(dict(id=tag, argv=values))

    add('empty', prefix + [''])
    add('short', prefix + ['b'])
    add('unicode', prefix + ['青 山'])
    if paths:
        add('trailing', prefix + ['dir/青///'])
        add('separators', prefix + ['a//b///c'])
    if batch:
        for i in range(3):
            pair = ['ab', '青']
            pair.insert(i, '')
            add('empty-' + str(i), prefix + pair)
        add('all-empty', prefix + ['', '', ''])
    for limit in sorted(limits):
        for length in (limit-1, limit, limit+1):
            for wide in (False, True):
                tag = str(length) + ('-wide' if wide else '-ascii')
                value = _sized(length, wide)
                add('value-' + tag, prefix + [value])
                if paths:
                    add('component-' + tag, prefix + ['d/' + value])
                    add('whole-' + tag, prefix + [_sized(length-2, wide) + '/z'])
                    add('trailing-' + tag, prefix + ['d/' + value + '///'])
                    if batch:
                        add('mixed-' + tag, prefix + ['s', 'd/' + value, ''])
    for i, vector in enumerate(combinations):
        add('extra-' + str(i), vector.copy())
    require(rows, '无可用新样本')
    return rows


def _read(matrix, trace, start, end):
    require(type(matrix) is list and all(type(c) is dict and type(c.get('id')) is str
            and c['id'] and _args(c.get('argv')) for c in matrix)
            and len({c['id'] for c in matrix}) == len({tuple(c['argv']) for c in matrix}) == len(matrix),
            '边界矩阵重复或缺参数')
    require(type(trace) is list and len(trace) == len(matrix) > 0, '边界读数缺失或多余')
    result = []
    previous = start
    for case, row in zip(matrix, trace):
        require(type(row) is dict and set(row) == {
            'id', 'argv', 'started', 'ended', 'pid', 'stdout', 'stderr', 'code'
        } and row['id'] == case['id'] and row['argv'] == case['argv'], '边界编号、顺序或参数不符')
        require(all(type(row[k]) is int for k in ('started','ended','pid','code'))
                and row['pid'] > 0 and previous <= row['started'] < row['ended'] <= end
                and row['code'] >= 0, row['id'] + ' 进程或时点待核')
        previous = row['ended']
        for stream in ('stdout', 'stderr'):
            value = row[stream]
            require(type(value) is str and bytes.fromhex(value).hex() == value, '双流须为逐字节小写 hex')
        result.append([row['stdout'], row['stderr'], row['code']])
    return result


def observed(matrix, trace):
    """Produce the standard receipt text from real rows, never from the expected result."""
    return json.dumps(_read(matrix, trace, 1, 2**63-1))


def separate(left, right):
    """On one host, even a reused PID must refer to disjoint process lifetimes."""
    ends = {}
    for row in sorted(left + right, key=lambda r: r['started']):
        require(row['started'] >= ends.get(row['pid'], 0), '同一 PID 的两侧进程时段重叠')
        ends[row['pid']] = row['ended']


def compare(matrix, original, execution):
    """Diagnostics only. Nonzero matches are not successful invocations."""
    expected, actual = [_read(matrix, rows, 1, 2**63-1) for rows in (original, execution)]
    separate(original, execution)
    require(any(x[2] == 0 for x in expected), '原版全为错误退出，核适用范围')
    return dict(differences=[dict(id=case['id'], fields=[k for k,a,b in zip(
        ('stdout','stderr','code'), left, right) if a != b])
        for case,left,right in zip(matrix,expected,actual) if left != right],
        original_errors=[c['id'] for c,r in zip(matrix,expected) if r[2] != 0])


def plan(feature, eid, dependencies, spec, baseline, *, replaces=None):
    """Build a new-sample plan. Batch re-creates the full input from the actual card."""
    return dict(feature=feature, id=eid, dependencies=dependencies, case='新样本',
                argv_group=dict(spec=spec, baseline=baseline), replaces=replaces)


def material(samples, group, locked):
    require(type(group) is dict and set(group) == {'spec','baseline'}
            and type(group['spec']) is dict, '边界预锁资料不全')
    matrix = cases(samples, **group['spec'])
    values = _read(matrix, group['baseline'], 1, locked - 1)
    require(any(x[2] == 0 for x in values), '边界组无正常读数')
    return json.dumps(matrix, ensure_ascii=False), json.dumps(values)


def verify(lock, data):
    matrix = json.loads(lock['input'])
    actual = _read(matrix, data['trace'], data['started'], data['ended'])
    require(json.dumps(actual) == lock['expected'], '边界逐项读数不符，请对照原件退修')
