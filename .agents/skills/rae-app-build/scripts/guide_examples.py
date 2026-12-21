"""Optional host-side comparison of reviewed, ready-to-run CLI examples. No execution."""

from collections import Counter
from pathlib import PurePosixPath

import stage
import verified

DOCS = ('README.md', verified.MANUAL)
FIELDS = ('cwd', 'argv', 'stdin', 'inputs', 'stdout', 'stderr', 'code')


def pin(files, bundle):
    """Bind the validated stage-seven snapshot and actual unpacked files (relative path -> bytes)."""
    stage.require(verified.kind(files) == '命令行' and verified.verdict(files)['有效阶段'] == 7,
                  '须核本版命令行第七阶段')
    stage.require(bundle and all(type(v) is bytes for v in bundle.values()), '须核解包实物')
    entry, payload = verified.delivery(files)
    for name, body in (payload if entry else stage.sources(files)).items():
        stage.require(bundle.get(name) == stage.raw(body), '交付实物与七阶段不同')
    for name in DOCS:
        stage.require(bundle.get(name) == stage.raw(files[name]), '随附说明与七阶段不同')
    return stage.digest([files[stage.STATE], files[verified.history(7)], bundle])


def _path(value):
    return (type(value) is str and value and not PurePosixPath(value).is_absolute()
            and PurePosixPath(value).as_posix() == value and '..' not in value.split('/')
            and '\\' not in value and ':' not in value)


def _block(layout, example):
    """Exact, independently pinned block. Literals are bytes, field slots are names."""
    parts, keys = [], set()
    for token in layout:
        if type(token) is bytes:
            parts.append(token)
            continue
        if token not in ('command', 'stdout', 'stderr', 'code', 'stdout.hex', 'stderr.hex',
                         'stdout.digits', 'stderr.digits'):
            return None, set()
        key = token.split('.')[0]
        value = example.get(key)
        if key == 'code' and type(value) is int:
            value = str(value).encode()
        if type(value) is not bytes or (not value and not token.endswith('.hex')):
            return None, set()
        if token.endswith('.hex'):
            value = b'hex:' + value.hex().encode()
        elif token.endswith('.digits'):
            value = value.hex().encode()
        parts.append(value)
        keys.add(key)
    return b''.join(parts), keys


def compare(files, bundle, *, frozen, examples, runs, covered):
    """Compare independent records in memory, never execute or parse instructions.

    Host verifies custody, scope, command semantics, reference targets and full
    block boundaries before measuring. Pass pin(files, bundle) from that review.
    Each reviewed example has id, command bytes, FIELDS, and blocks. A block is
    (doc, start, end, layout) with half-open byte offsets. Use e.g.
    [b'Output: ', 'stdout', b'Run: ', 'command', b'\\n'] or a reviewed literal
    reference (bytes) to this id. Pair command and results in each non-reference
    block. stdout.digits uses plain lowercase hex for nonempty data, stdout.hex
    uses hex: followed by digits even for empty streams (likewise for stderr).
    inputs maps bundle-relative paths to SHA256.
    Each independent run supplies id, pin, unique run id and actual FIELDS
    (cwd relative to root, ordered argv, raw stdin/out/err, input hashes, exit).
    Keep external inputs, installation steps and unreviewed examples separate.
    """
    current = pin(files, bundle)
    ids = [e['id'] for e in examples]
    counts = Counter(r.get('run') for r in runs)
    faults = {key: set() for key in ids}
    occupied = []
    for e in examples:
        key = e['id']
        bad = faults[key]
        if not key or ids.count(key) != 1:
            bad.add('示例编号')
        if frozen != current:
            bad.add('版本')
        if (not e.get('command') or not _path(e.get('cwd')) or type(e.get('argv')) is not list or not e['argv']
                or not all(type(a) is str for a in e['argv']) or type(e.get('code')) is not int
                or any(type(e.get(k)) is not bytes for k in ('command','stdin','stdout','stderr'))):
            bad.add('审核依据')
        if type(e.get('inputs')) is not dict or any(
            not _path(p) or p not in bundle or verified.sha(bundle[p]) != h
            for p,h in e['inputs'].items()
        ):
            bad.add('随附输入')
        required = {k for k in ('stdout','stderr') if e.get(k)}
        paired = False
        for doc, start, end, layout in e.get('blocks', []):
            if (doc not in DOCS or type(start) is not int or type(end) is not int
                    or not 0 <= start < end <= len(bundle[doc])):
                bad.add('区间')
                continue
            for name, left, right, other in occupied:
                if name == doc and start < right and left < end:
                    bad.add('区间重叠')
                    faults[other].add('区间重叠')
            occupied.append((doc, start, end, key))
            if type(layout) is bytes:
                expected, fields = layout, set()
            else:
                expected, fields = _block(layout, e)
                if ('command' in fields and fields.intersection(('stdout','stderr'))
                        and required <= fields):
                    paired = True
                else:
                    bad.add('缺同块命令或预期')
            if bundle[doc][start:end] != expected:
                bad.add(doc)
        if not paired:
            bad.add('命令或预期缺证')
        matching = [r for r in runs if r.get('id') == key]
        if len(matching) != 1:
            bad.add('缺实测或重复')
            continue
        run = matching[0]
        if not run.get('run') or counts[run['run']] != 1 or run.get('pin') != current:
            bad.add('实测来源或版本')
        bad.update(k for k in FIELDS if k not in run or type(run[k]) != type(e.get(k)) or run[k] != e[k])
    return dict(交付摘要=current, 逐例={key:sorted(v) for key,v in faults.items()},
                未列明实测=sum(r.get('id') not in faults for r in runs),
                仅列明范围相符=bool(ids) and covered is True and len(runs)==len(ids) and not any(faults.values()),
                限制='只核已审即跑示例。另核枚举、引用含义、执行来源及自备或安装条件，不代替原判')
