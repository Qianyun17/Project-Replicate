import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.agents/skills/rae-app-build/scripts'))
import stage as s


def document(fields):
    return ''.join('## '+k+'\n样例证据记录\n' for k in fields)


def complete(files,n):
    records=json.loads(files.get(s.STATE,'{"完成":[]}'))['完成']
    result='合成测试完成'
    stamp=s.token(files,n,records[-1]['摘要'] if records else '',result)
    records.append(dict(阶段=n,结论=result,摘要=stamp))
    return {**files,s.STATE:json.dumps(dict(完成=records))}


class Flow(unittest.TestCase):
    def test_crlf(self):
        body = '## Title\r\nBody'
        self.assertEqual(s.doc({'doc': body}, 'doc', ['Title']), body)
        with self.assertRaises(ValueError):
            s.doc({'doc': body + '\r\n## Empty\r\n'}, 'doc', ['Empty'])

    def setUp(self):
        self.f={'00 项目管理/接手核对.md':document(['目标与授权','原始资料链接','已有成果与基线','暂停与范围核对'])}
        self.f=complete(self.f,1)
        self.f[s.DATA]=(ROOT/'02 应用复刻与开发/功能模板.json').read_text()
        self.f[s.SCOPE]=document(s.DOCS[s.SCOPE])
        self.f['01 产品需求/原版核对.md']=document(['原版证据','保留修改新增排除','页面与交互','对照样本'])
        self.f=complete(self.f,2)
        self.f[s.PLAN]=document(s.DOCS[s.PLAN]+['界面方案','模板匹配','任务依赖与分工','验收标准'])
        stamp=s.proposal(self.f,s.parse(self.f[s.DATA]))
        self.r=dict(方案摘要=stamp,主控裁决='通过',主控依据='复核测试结果',阻塞项=[],独立评审=[
            dict(厂商=i,模型='测试',回执='fixture-'+i,方案摘要=stamp,发现='样例',依据='样例',建议='样例',主控处理='采纳',理由='测试') for i in 'AB'])
        self.f[s.REVIEW]=json.dumps(self.r)

    def test_pause(self):
        note='00 项目管理/接手核对.md'
        start={note:self.f[note]}
        for files in ({**start,s.HOLD:'暂停'},{note:start[note]+'用户明确暂停，禁止继续开发'}):
            with self.assertRaisesRegex(ValueError,'已暂停'):
                s.transition(files,complete(files,1))
        self.assertEqual(s.transition(start,{**start,s.HOLD:'暂停'}),0)
        with self.assertRaisesRegex(ValueError,'已暂停'):
            s.transition(start,complete(start,1),True)

    def test_skip(self):
        with self.assertRaises(ValueError):s.transition({},self.f)
        with self.assertRaises(ValueError):s.transition(self.f,{**self.f,s.CODE+'app.py':'print(1)'})
        with self.assertRaises(ValueError):s.transition(self.f,{**self.f,s.PROBE:'实验'})

    def test_placeholder(self):
        with self.assertRaises(ValueError):complete({**self.f,s.PLAN:self.f[s.PLAN].replace('样例证据记录','待填写')},3)

    def test_review(self):
        for key,value in [('厂商','a'),('回执','fixture-A'),('方案摘要','旧版'),('理由','')]:
            r=json.loads(self.f[s.REVIEW])
            r['独立评审'][1][key]=value
            with self.assertRaises(ValueError):complete({**self.f,s.REVIEW:json.dumps(r)},3)
        reviewed=complete(self.f,3)
        with self.assertRaises(ValueError):s.progress({**reviewed,s.PLAN:self.f[s.PLAN]+'新版'})

    def test_full(self):
        f=complete(self.f,3)
        self.assertEqual(s.transition(self.f,f),3)
        g=complete({**f,s.PROBE:document(['输入与命令','阈值与实测','依赖与成本','结论与后备'])},4)
        self.assertEqual(s.transition(f,g),4)
        rows=s.parse(g[s.DATA])
        for r in rows.values():r.update(开发='完成',人工='')
        h=complete({**g,s.DATA:json.dumps(rows),s.CODE+'app.py':'print(1)','03 功能开发/联调.md':document(['启动入口','主流程','异常恢复'])},5)
        self.assertEqual(s.transition(g,h),5)
        with self.assertRaises(ValueError):complete(h,6)
        for r in rows.values():r.update(验收='通过',证据=s.TEST)
        j=complete({**h,s.DATA:json.dumps(rows),s.TEST:document(s.DOCS[s.TEST])},6)
        self.assertEqual(s.transition(h,j),6)
        docs = {**{p:document(v) for p,v in s.DOCS.items()},**j}
        with self.assertRaisesRegex(ValueError,'流程复盘'):
            s.transition(j,complete(docs,7))
        with self.assertRaisesRegex(ValueError,'流程复盘'):
            s.inspect_stage(docs,7)
        old=json.loads(j[s.STATE])['完成']
        stamp=s.token(docs,7,old[-1]['摘要'],'旧版',legacy=True)
        old.append(dict(阶段=7,结论='旧版',摘要=stamp))
        legacy={**docs,s.STATE:json.dumps(dict(完成=old))}
        self.assertEqual(len(s.progress(legacy)),7)
        with self.assertRaisesRegex(ValueError,'流程复盘'):
            s.transition(j,legacy)
        k=complete({**docs,s.REPORT:document(s.FIELDS)},7)
        with self.assertRaises(ValueError):
            s.progress({**k,s.REPORT:document(s.FIELDS)+'改动'})
        self.assertEqual(s.transition(j,k),7)
        with self.assertRaises(ValueError):s.progress({**k,s.CODE+'app.py':'print(2)'})

    def test_pull_request_regression(self):
        # Same shape as the rejected public PR, plus a valid first-stage change.
        path=s.CODE+'probe.py'
        with self.assertRaisesRegex(ValueError,'技术验证前'):
            s.transition({}, {path:'# synthetic probe'})
        with self.assertRaisesRegex(ValueError,'技术验证前'):
            s.transition(self.f,{**complete(self.f,3),path:'print(1)'})
        first={'00 项目管理/接手核对.md':self.f['00 项目管理/接手核对.md']}
        self.assertEqual(s.transition({},complete(first,1)),1)
    def test_current_ai_review(self):
        solo=dict(审核方式='当前AI',方案摘要=self.r['方案摘要'],环境检查='本地无其他授权连接',
                  当前AI='当前会话',发现='需要补充失败恢复',依据='示例风险表',
                  处理='已核实重试路径',主控依据='风险已处理',阻塞项=[],主控裁决='通过',独立评审=[])
        def checked(record):
            return complete({**self.f,s.REVIEW:json.dumps(record)},3)
        self.assertEqual(s.transition(self.f,checked(solo)),3)
        for field,bad in [('方案摘要','旧摘要'),('主控裁决','拒绝'),('环境检查','待填写'),
                          ('发现',''),('依据',''),('处理',''),('阻塞项',['未完成']),
                          ('审核方式','跳过'),('独立评审',self.r['独立评审'])]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                checked({**solo,field:bad})

    def test_no_local_clients(self):
        from unittest.mock import patch
        with patch.object(s.shutil,'which',return_value=None),patch('builtins.print') as output:
            s.review_status()
        self.assertIn('无',str(output.call_args_list))
