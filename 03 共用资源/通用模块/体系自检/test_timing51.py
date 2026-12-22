import copy
import unittest

from test_verified import rae, stage


class Timing(unittest.TestCase):
    def test_ready(self):
        trial = dict(basis=dict(feature='F001',entry='main a.py',
                                dependencies={'common.py':'a','main a.py':'b'}),
                     runs={'正常':{},'撤实现':{}})
        for recovery in (False, True):
            if recovery:
                trial['runs']['省略恢复'] = {}
            before = copy.deepcopy(trial)
            data = rae.trial_result(trial)
            self.assertEqual(data['单项预检'],before)
            self.assertEqual(data['摘要'],stage.digest(before))
            self.assertEqual(data['有效阶段'],4)
            view = data['分项交接']
            self.assertEqual(view['功能'],'F001')
            self.assertEqual(view['独占入口'],'main a.py')
            self.assertEqual(set(view['本项依赖']),set(before['basis']['dependencies']))
            for word in ('controller.run','立即','逐方','占位','不重发'):
                self.assertIn(word,view['下一步'])
            self.assertEqual('恢复待核' in view['范围'],not recovery)
