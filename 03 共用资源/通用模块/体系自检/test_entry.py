from pathlib import Path
import subprocess, sys, json, unittest

class Entry(unittest.TestCase):
    def test_entry(self):
        script = Path(__file__).resolve().parents[3]/'00 工作台/系统配置/start.py'
        data = json.loads(subprocess.check_output([sys.executable,'-B',script,'--eval']))
        self.assertEqual(len(data['行为评测']), 15)
        self.assertTrue(all(len(d)==5 and set(d.values())=={'未验证'} for d in data['行为评测'].values()))
        for key in data['暂停']:
            held = json.loads(subprocess.check_output([sys.executable,'-B',script,key,'--run']))
            self.assertIn('暂停',held['接手']['状态'])
