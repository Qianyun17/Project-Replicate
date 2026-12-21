import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rae
import comparison as c


class Comparison(unittest.TestCase):
    def setUp(self):
        self.row = '|F001|读稿|按集查看正文|已实现|仅本机|浏览器实测|'
        self.text = '已实现 1/1（100%）\n' + c.HEADER + '\n|---|---|---|---|---|---|\n' + self.row

    def check(self, body, extra=(), link=c.LINK):
        return c.validate({'README.md': link, c.NAME: body}, ['F001'], extra)

    def test_counts(self):
        body = self.text + '\n' + self.row.replace('F001', 'R020')
        self.assertEqual(self.check(body, ['R020']), (1, 1))
        self.assertEqual(self.check(self.text.replace('已实现|', '待核|').replace('1/1（100%）','0/1（0%）')), (0,1))

    def test_bad_records(self):
        for bad in ('', c.template(['F001']), self.text.replace('1/1','1/10'),
                    self.text+'\n'+self.row, self.text.replace('F001','F002'),
                    self.text.replace('仅本机',''), self.text.replace('已实现|','已签收|')):
            with self.assertRaises(ValueError):
                self.check(bad)
        with self.assertRaises(ValueError):
            self.check(self.text, ['S00'])
        with self.assertRaises(ValueError):
            self.check(self.text, link='未链接')

    def test_prepare_preserves_existing(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp).resolve()
            files={rae.v.card(2): '{"功能":{"F009":{},"F008":{}}}', rae.v.card(7): '{}'}
            rae.prepare(p, files, [None]*6)
            self.assertIn(c.LINK,(p/'README.md').read_text())
            self.assertIn('|F009|',(p/c.NAME).read_text())
            (p/c.NAME).write_text('已有数据')
            rae.prepare(p, files, [None]*6)
            self.assertEqual((p/c.NAME).read_text(),'已有数据')
