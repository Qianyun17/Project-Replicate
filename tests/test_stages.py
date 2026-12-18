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

    def test_skip(self):
        # Brand-new project on the branch may archive a valid stage chain in one step.
        self.assertEqual(s.transition({},self.f),2)
        with self.assertRaises(ValueError):s.transition(self.f,{**self.f,s.CODE+'app.py':'print(1)'})
        with self.assertRaises(ValueError):s.transition(self.f,{**self.f,s.PROBE:'实验'})


    def test_archive_and_maintenance(self):
        f=complete(self.f,3)
        g=complete({**f,s.PROBE:document(['输入与命令','阈值与实测','依赖与成本','结论与后备'])},4)
        rows=s.parse(g[s.DATA])
        for r in rows.values():r.update(开发='完成',人工='')
        h=complete({**g,s.DATA:json.dumps(rows),s.CODE+'app.py':'print(1)','03 功能开发/联调.md':document(['启动入口','主流程','异常恢复'])},5)
        for r in rows.values():r.update(验收='通过',证据=s.TEST)
        j=complete({**h,s.DATA:json.dumps(rows),s.TEST:document(s.DOCS[s.TEST])},6)
        k=complete({**{p:document(v) for p,v in s.DOCS.items()},**j},7)
        self.assertEqual(s.transition({},k),7)
        maintained={**k,'00 项目管理/AI接手说明.md':'# handoff\nupdated\n'}
        self.assertEqual(s.transition(k,maintained),7)
        # Even if stamps no longer match file digests, identical 阶段.json still allows maintenance.
        stale={**k,s.CODE+'app.py':'print(2)'}
        self.assertEqual(s.transition(stale,{**stale,'00 项目管理/AI接手说明.md':'# note\n'}),7)
        with self.assertRaises(ValueError):s.transition(h,{**h,'00 项目管理/AI接手说明.md':'# early\n'})

    def test_v6_archive(self):
        v6={
            '00 项目管理/执行/目标.json':json.dumps({'项目':'Demo'}),
            s.STATE:json.dumps({'版本':6,'完成':[{'阶段':i,'结论':'通过','摘要':f'{i:064x}'} for i in range(1,8)]}),
            s.CODE+'app.py':'print(1)\n',
        }
        for i in range(1,8):
            v6[f'00 项目管理/执行/{i}.json']=json.dumps({'阶段':i})
            side=f'00 项目管理/执行/{i}-review.json' if i<=3 else f'00 项目管理/执行/{i}-runs.json'
            v6[side]=json.dumps([{'ok':True}])
        self.assertEqual(s.transition({},v6),7)
        missing_run={k:v for k,v in v6.items() if k!='00 项目管理/执行/4-runs.json'}
        with self.assertRaises(ValueError):s.transition({},missing_run)
        missing_code={k:v for k,v in v6.items() if k!=s.CODE+'app.py'}
        with self.assertRaises(ValueError):s.transition({},missing_code)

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
        k=complete({**{p:document(v) for p,v in s.DOCS.items()},**j},7)
        self.assertEqual(s.transition(j,k),7)
        with self.assertRaises(ValueError):s.progress({**k,s.CODE+'app.py':'print(2)'})
