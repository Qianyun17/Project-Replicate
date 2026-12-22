import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / '.agents/skills/rae-app-teardown/scripts'


class Recommendation(unittest.TestCase):
    def test_names_do_not_authorize_execution(self):
        def ask(*args):
            out = subprocess.check_output([sys.executable, '-IBS', '-X', 'utf8',
                                           str(SCRIPTS / 'dispatch/recommend.py'), *args])
            report = json.loads(out)
            self.assertFalse(report['已执行'])
            return {row['id'] for row in report['候选']}

        self.assertIn(66, ask('核对费用', 'missing.xlsx'))
        self.assertIn(58, ask('视频剪辑'))
        self.assertFalse(ask('xyzzy'))
        self.assertFalse({18, 26} & ask('Medusa Grok Build', 'app.apk'))

    def test_invalid_exports_do_not_match(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ('first.xlsx', 'second.xlsx')]
            for path in paths:
                path.write_bytes(b'not an export')
            run = subprocess.run([sys.executable, '-IBS', '-X', 'utf8',
                                  str(SCRIPTS / 'dispatch/recommend.py'), '--compare', *paths],
                                 capture_output=True)
            self.assertEqual(run.returncode, 2)
            self.assertNotIn('match', json.loads(run.stdout))
