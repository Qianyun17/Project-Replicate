import json
import unittest
import test_verified
import stage as s
import verified as v
import correction


class Preview(unittest.TestCase):
    def setUp(self):
        run = test_verified.RealRun()
        self.addCleanup(run.doCleanups)
        run.setUp()
        run.prepare_two(web=True)
        self.f = s.snapshot(run.p)

    def example(self, raw='20', field='20', event='input'):
        f = self.f.copy()
        two = v.read(f, v.card(2))
        feat = two['功能']['F001']
        feat['输出'] = field
        two['倒查']['F001']['结果'] = '20'
        retry = feat['样本']['异常恢复']
        retry['动作事件'] = event
        retry['原版读回'][-1]['换算读数'] = raw
        f[v.card(2)] = json.dumps(two)
        del f[v.review(2)]
        first = v.validate(self.f)[0]
        stamp = v.material(f, 2, first['摘要'])
        f[v.review(2)] = json.dumps(v.approval(f, 2, stamp))
        f[s.STATE] = json.dumps(dict(版本=6, 完成=v.judge(f)[0]))
        self.assertEqual(len(v.validate(f)), 2)
        return f, {'F001': dict(feature='F001',entry='R1',event='load', readings=retry['原版读回'])}

    def test_replay(self):
        for raw in ('20','"20"'):
            f, obs = self.example(raw, event='hashchange')
            head = s.digest(f)
            result = correction.preview(f, obs, current_grant=lambda:s.digest([head,obs]))
            self.assertEqual(result['变动']['F001']['表示变化'], raw != '20')
            self.assertEqual(s.digest(f), head)
            self.assertNotEqual(result['拟审摘要'], v.read(f,v.review(2))['摘要'])

    def test_limits(self):
        f, obs = self.example()
        def reject(files, proof):
            with self.assertRaises(ValueError):
                correction.preview(files,proof,current_grant=lambda:s.digest([s.digest(files),proof]))
        for k in (s.HOLD, v.review(3), v.history(4), s.CODE+'app.py',v.PACKAGE+'app.py'):
            reject({**f,k:'{}'},obs)
        reject(*self.example(json.dumps('"20"')))
        reject(*self.example('"20"',field='other'))
        reject(*self.example(True))
        reject(f,{'F001':dict(obs['F001'],feature='F002')})
        reject(f,{'F001':dict(obs['F001'],readings=[])})
        grant = iter([s.digest([s.digest(f),obs]), None])
        with self.assertRaises(ValueError):
            correction.preview(f,obs,current_grant=lambda:next(grant))
