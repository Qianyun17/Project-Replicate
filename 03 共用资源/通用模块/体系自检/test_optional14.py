import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import issue_workflow as w
from test_workflow import through_four, resources, s

class OptionalTest(unittest.TestCase):
    def test_opt_in(self):
        files = through_four()
        rows = s.parse(files[s.DATA])
        links = [dict(厂商=x, 模型='example', 连接依据='test') for x in ['Codex','Gemini']]
        for count in range(3):
            result = resources.quorum(files, rows, {'连接':links[:count]})
            self.assertFalse(result['任务包'])
        self.assertEqual(len(resources.quorum(files,rows,{'连接':links,'审核方式':'多厂商'})['任务包']), 2)
        with self.assertRaises(ValueError):
            resources.quorum(files,rows,{'连接':links[:1],'审核方式':'多厂商'})

    def test_late(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'proof').write_text('fixture')
            key=w.record(p,'A','problem','details',[],'复刻问题')['id']
            def update(n,state,proof=True,flag=True):
                return w.transition(p,key,n,state,'workaround',['proof'] if proof else [],candidate_confirmation=flag)
            with self.assertRaises(ValueError): update(1,'open',False)
            with patch.object(w,'local_index',side_effect=OSError('offline')):
                with self.assertRaises(ValueError): update(1,'open')
            self.assertEqual(w.status(p,'A')[0]['revision'],1)
            self.assertTrue(update(1,'open')['candidate_confirmation'])
            with self.assertRaises(ValueError): update(1,'fixed')
            self.assertTrue(update(2,'fixed',flag=False)['candidate_confirmation'])
            update(3,'verified')
            with self.assertRaises(ValueError): update(4,'closed')
            update(4,'closed',flag=False)
            self.assertTrue(update(5,'open',flag=False)['candidate_confirmation'])
            index=p/'.local/issue-workflow/issue-index.json'
            self.assertIn('"candidate_confirmation": true',index.read_text(encoding='utf-8'))
            w.share(p,key,'复刻问题','public','Example')
            self.assertNotIn('candidate_confirmation',json.dumps(w.public_list(p,'Example')))
