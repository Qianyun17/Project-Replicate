"""One synchronous attempt on caller-reviewed data. No commands or input paths."""
from pathlib import PurePath
import re

from .supervision import _compare_bytes, _export_tool, _hash, check_receipt, plan


def run_task(question, *, authorize, exports=None, manifests=None, names=(), adapters=None):
    """The trusted host supplies the authority and exactly one kind of execution input.

    exports is a pair of (logical name, reviewed bytes). For receipt contracts only,
    adapters maps tool id to (reviewed input SHA256, fixed no-argument host function
    returning receipt bytes). The host binds each function to the audited input and
    checks origin independently. authorize(tool_id, ordered_hashes) must return True
    under current authority for this task. Never populate these hooks from a project.
    """
    report = dict(stage='select', attempted=False, adoption_verified=False,
                  next='controller_review')

    def finish(status, **fields):
        return dict(report, status=status, **fields)

    try:
        options = {c['id']: c['portable_mode'] for c in plan(question, manifests, names)}
        report['candidates'] = list(options)
        if not options:
            return finish('unmatched')
        report['stage'] = 'bind'
        if exports is not None:
            if adapters is not None:
                return finish('ambiguous')
            (left, a), (right, b) = exports
            if not all(type(n) is str and n for n in (left, right)) or left == right:
                return finish('invalid_exports')
            ext = PurePath(left).suffix.lower()
            if not ext or ext != PurePath(right).suffix.lower():
                return finish('invalid_exports')
            if not all(type(data) is bytes and 0 < len(data) <= 12582912 for data in (a, b)):
                return finish('invalid_exports')
            try:
                tool = _export_tool(ext)
            except KeyError:
                return finish('unsupported_format')
            if options.get(tool) != 'compare':
                return finish('task_mismatch')
            pins = (_hash(a), _hash(b))
        else:
            hooks = adapters or {}
            ready = [i for i in hooks if type(i) is int and options.get(i) == 'receipt_only']
            if not ready:
                return finish('host_required')
            if len(ready) != 1:
                return finish('ambiguous')
            tool = ready[0]
            pin, invoke = hooks[tool]
            if type(pin) is not str or not re.fullmatch('[a-f0-9]{64}', pin) or not callable(invoke):
                return finish('invalid_adapter')
            pins = (pin,)
        report.update(stage='authorize', tool=tool, inputs=pins)
        if authorize(tool, pins) is not True:
            return finish('denied')
        if exports is not None:
            report.update(stage='compare', attempted=True)
            result = _compare_bytes(tool, (a, b))
            if result['match']:
                return finish('match', result=result, next='review_scope')
            return finish('different', result=result)
        report.update(stage='invoke', attempted=True, origin_verified=False,
                      next='controller_check_outcome_before_retry')
        raw = invoke()
        report['stage'] = 'receipt'
        if type(raw) is bytes and len(raw) <= 512000:
            report['receipt_sha256'] = _hash(raw)
        return finish('receipt_only', result=check_receipt(tool, raw), next='verify_origin')
    except Exception as exc:
        return finish('failed', error=type(exc).__name__)
