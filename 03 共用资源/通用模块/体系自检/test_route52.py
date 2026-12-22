"""Failure advice uses the recorded attempt and never edits the issue history."""
import contextlib
import io
from pathlib import Path
import unittest
from unittest.mock import patch

import issue_workflow as issues
import test_route38 as base
from test_route38 import rae, s, v


class Advice(unittest.TestCase):
    setUp = base.Route.setUp
    act = base.Route.act
    put = base.Route.put
    check = base.Route.check
    script = base.Route.script
    prepare_two = base.Route.prepare_two
    ready = base.Route.ready

    def test_marker(self):
        self.ready()
        self.script(4, "print({'F001':'private-value'})")
        stream = io.StringIO()
        with contextlib.redirect_stderr(stream):
            out, ok = rae.advance(self.p, 'run')
        self.assertFalse(ok)
        text = stream.getvalue()
        tag = out['失败登记核对']['记录'][0]['标记']
        self.assertIn(tag, text.splitlines())
        self.assertIn("执行层失败即回报", text)
        self.assertLess(text.index('history'), text.index('修复'))
        self.assertNotIn('private-value', text)
        self.script(4, "print({'F001':'70'})")
        clean = io.StringIO()
        with contextlib.redirect_stderr(clean):
            self.assertTrue(rae.advance(self.p, 'run', '改正换算倍率并复验')[1])
        self.assertNotIn('RAE失败记录', clean.getvalue())
        self.assertNotIn('重新分派', clean.getvalue())

    def test_timeout_and_broken_chain(self):
        self.ready()
        self.script(4, "print({})")
        self.act('run')
        row, = v.read(s.snapshot(self.p), v.history(4))
        for n in v.SCRIPTS:
            marker = rae.failure_reference(n, [row])
            self.assertEqual(marker, f'RAE失败记录 {n} {s.digest(row)}')
            self.assertIn('待核', rae.failure_reference(n, [row, row]))
        timeout = dict(row, 退出码=None, 实得={}, 日志摘要='')
        self.assertNotIn('RAE失败记录', rae.failure_reference(7, [timeout]))

    def test_open_only(self):
        self.ready()
        self.script(4, "print({})")
        cue = '同因同解法'
        def status():
            return self.act('status')[0]['续办']
        self.assertNotIn(cue, status())
        evidence = [(self.p / v.SCRIPTS[4]).as_posix()]
        r = issues.record(Path.cwd(), 'Units', '临时对照', '保留首轮差异', evidence)
        self.assertIn(cue, status())
        with patch.object(issues, 'status', side_effect=OSError('unavailable')):
            self.assertNotIn(cue, status())
        f = {**s.snapshot(self.p), rae.intake.NOTE:'用户暂停本次复刻。'}
        self.assertNotIn(cue, rae.advance(self.p,'status',status_files=f)[0]['续办'])
        for state in ('fixed', 'verified', 'closed'):
            r = issues.transition(Path.cwd(), r['id'], r['revision'], state, '夹具状态对照', evidence)
            self.assertNotIn(cue, status())

    def test_unrun_is_not_an_attempt(self):
        self.ready()
        self.script(4, "print({})")
        (self.p / s.CODE / 'early.py').write_text('pass')
        stream = io.StringIO()
        with contextlib.redirect_stderr(stream):
            out, ok = rae.advance(self.p, 'run')
        self.assertFalse(ok)
        self.assertEqual(out['失败登记核对']['未运行'], [[4, 1]])
        self.assertNotIn('RAE失败记录', stream.getvalue())
