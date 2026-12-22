"""New synthetic scenarios for the extracted text comparator."""
import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / '文本逐字对照/text_fidelity.py'
spec = importlib.util.spec_from_file_location('text_fidelity', MODULE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
fidelity = module.fidelity


class TextFidelity(unittest.TestCase):
    def test_missing_and_exact_utf8(self):
        self.assertIn('缺少候选稿', fidelity('稿', None))
        self.assertIn('共 5 字节', fidelity('稿\r\n', '稿\r\n'))
        self.assertIn('共 0 字节', fidelity('', ''))

    def test_line_endings_and_hidden_characters(self):
        original = '\ufeff甲\t乙\r\n末'
        candidate = '甲\u200b乙\n末\u00a0\r'
        got = fidelity(original, candidate)
        self.assertIn('-〔BOM〕甲〔Tab〕乙␍␊\n', got)
        self.assertIn('+甲〔零宽空格〕乙␊\n', got)
        self.assertIn('-末〔行末无换行〕\n', got)
        self.assertIn('+末〔不换行空格〕␍\n', got)

    def test_long_diff_reports_excerpt(self):
        given = '原\n' * 5000
        changed = '改\n' * 5000
        got = fidelity(given, changed)
        self.assertTrue(got.endswith('请分段比对。'))
        self.assertLess(len(got), 3700)
        self.assertIn('-原␊', got)

    def test_doc_review_does_not_normalize_unicode(self):
        got = fidelity('café\n', 'cafe\u0301\n')
        self.assertIn('-café␊', got)
        self.assertIn('+cafe\u0301␊', got)


if __name__ == '__main__':
    unittest.main()
