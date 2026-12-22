"""No network, executables, or files supplied by a target."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


root = Path(__file__).resolve().parents[3]
entry = root / '.agents/skills/rae-app-teardown/scripts/dispatch/__init__.py'
spec = importlib.util.spec_from_file_location('_tool_task119', entry)
tools = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = tools
spec.loader.exec_module(tools)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ToolTask(unittest.TestCase):
    def test_no_authorized_route(self):
        authorize = Mock(return_value=True)
        hook = Mock()
        adapter = digest(b'input'), hook
        cases = [
            ('unknown', {}, 'unmatched'),
            ('Python回归', {'adapters': {56: adapter}}, 'host_required'),
            ('网页操作 请求异常', {'adapters': {53: adapter, 54: adapter}}, 'ambiguous'),
            ('网页操作', {'adapters': {53: ('', hook)}}, 'invalid_adapter'),
            ('网页操作', {'exports': [('a.png', b'1'), ('b.png', b'2')]}, 'task_mismatch'),
            ('图像尺寸', {'exports': [('a.png', b'1'), ('b.png', 'cmd')]}, 'invalid_exports'),
        ]
        for question, kwargs, expected in cases:
            with self.subTest(expected):
                result = tools.run_task(question, authorize=authorize, **kwargs)
                self.assertEqual(result['status'], expected)
                self.assertFalse(result['attempted'])
        hook.assert_not_called()
        authorize.assert_not_called()

    def test_binding_and_failure(self):
        a, b = b'original', b'changed'
        exports = [('a.png', a), ('b.png', b)]
        approve = Mock(return_value=1)
        with patch.object(tools.supervision, '_read', side_effect=ImportError('private')) as read:
            denied = tools.run_task('图像尺寸', exports=exports, authorize=approve)
            self.assertEqual(denied['status'], 'denied')
            approve.assert_called_once_with(62, (digest(a), digest(b)))
            read.assert_not_called()
            approve.return_value = True
            failed = tools.run_task('图像尺寸', exports=exports, authorize=approve)
            self.assertEqual((failed['status'], failed['stage'], failed['error']),
                             ('failed', 'compare', 'ImportError'))
            self.assertNotIn('private', str(failed))
            read.assert_called_once_with(a, 62)

    def test_receipt_is_not_execution_proof(self):
        raw = json.dumps(dict(before='old', after='new', input='new', reloaded='new',
                              download='new\n', matches=1)).encode()
        pin = digest(b'new')
        invoke = Mock(return_value=raw)
        approve = Mock(return_value=True)

        def run():
            return tools.run_task('下载验证', authorize=approve, adapters={53: (pin, invoke)})

        result = run()
        self.assertEqual(result['status'], 'receipt_only')
        self.assertFalse(result['origin_verified'])
        self.assertEqual(result['receipt_sha256'], digest(raw))
        approve.assert_called_once_with(53, (pin,))
        invoke.assert_called_once_with()
        invoke.return_value = raw.replace(b'old', b'new')
        invalid = run()
        self.assertEqual((invalid['status'], invalid['stage']), ('failed', 'receipt'))
        self.assertEqual(invalid['receipt_sha256'], digest(invoke.return_value))
        invoke.side_effect = TimeoutError('private')
        unknown = run()
        self.assertEqual(unknown['next'], 'controller_check_outcome_before_retry')
        self.assertEqual(invoke.call_count, 3)
        approve.return_value = False
        self.assertFalse(run()['attempted'])
        self.assertEqual(invoke.call_count, 3)

    def test_image(self):
        try:
            from PIL import Image
        except ImportError:
            result = tools.run_task('图像尺寸', authorize=lambda *_: True,
                                    exports=(('a.png', b'1'), ('b.png', b'2')))
            self.assertEqual(result['status'], 'failed')
            self.assertIn(result['error'], ('ImportError', 'ModuleNotFoundError'))
            return

        def image(value):
            buf = io.BytesIO()
            im = Image.new('RGB', (3, 4))
            im.putpixel((1, 2), value)
            im.save(buf, format='PNG')
            return buf.getvalue()

        a, b = image((0, 0, 0)), image((2, 3, 4))
        for other, expected in ((a, 'match'), (b, 'different'), (b'bad', 'failed')):
            with self.subTest(expected):
                result = tools.run_task('图像尺寸', authorize=lambda *_: True,
                                        exports=(('a.png', a), ('b.png', other)))
                self.assertEqual(result['status'], expected)
                self.assertFalse(result['adoption_verified'])
                if expected != 'failed':
                    self.assertEqual(result['result']['different_units'], [1] if other != a else [])


if __name__ == '__main__':
    unittest.main()
