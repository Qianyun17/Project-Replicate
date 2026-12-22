"""Temporary records and test fixtures only. No application or human acceptance."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import test_stages as base
import checks
import delivery
import resources
import specification as spec
import stage as s

ROOT=base.ROOT
TEMPLATE=ROOT/'03 共用资源/项目模板/复刻规格.json'


def through_four():
    case=base.Flow()
    case.setUp()
    return base.complete({**base.complete(case.f,3),
        s.PROBE:base.document(['输入与命令','阈值与实测','依赖与成本','结论与后备'])},4)


def through_seven():
    files=through_four()
    rows=s.parse(files[s.DATA])
    for r in rows.values():
        r.update(开发='完成',人工='',验收='通过',证据=s.TEST)
    files.update({k:base.document(fields) for k,fields in s.DOCS.items() if k not in files})
    files.update({s.DATA:json.dumps(rows),s.CODE+'fixture.py':'# inert test marker',
                  '03 功能开发/联调.md':base.document(['启动入口','主流程','异常恢复']),
                  s.REPORT:base.document(s.FIELDS)})
    for n in (5,6,7):
        files=base.complete(files,n)
    return files


class Contracts(unittest.TestCase):
    def setUp(self):
        self.original=spec.read_object(TEMPLATE)['原版清单']
        self.original['F001'].update({k:'合成'+k for k in spec.FIELDS+['来源']})
        self.rows=spec.compile_rows(self.original)['清单']

    def test_incomplete(self):
        self.assertTrue(spec.gaps(self.rows,self.original,{}))
        self.rows['F001']['方式']='自研'
        self.assertFalse(spec.gaps(self.rows,self.original,{'F001':{f:'独立'+f for f in spec.DESIGN}}))
        self.assertIn('F001',spec.plan_text(self.rows,{}))
        self.original['F001']['依赖']='F001'
        with self.assertRaises(ValueError):
            spec.compile_rows(self.original)

    def test_compare(self):
        raw=spec.compare({},self.rows,self.original,{},{})
        self.assertEqual(raw['待办'],['F001'])
        self.original['F001']['原版版本']=raw['本方版本']
        a={'F001':{f:dict(版本=raw['本方版本'],样本='s',证据='证据1',结果='abc') for f in spec.DIMENSIONS}}
        self.assertFalse(spec.compare({},self.rows,self.original,a,a)['待办'])
        b=json.loads(json.dumps(a))
        b['F001']['操作']['结果']='def'
        self.assertTrue(spec.compare({},self.rows,self.original,a,b)['待办'])
        self.assertTrue(spec.compare({s.CODE+'f':'changed'},self.rows,self.original,a,a)['待办'])
        with self.assertRaises(ValueError):
            spec.compare({},{},{},{},{})
        self.original['F001']['原版版本']='new'
        self.assertTrue(spec.compare({},self.rows,self.original,a,a)['待办'])
        self.original['F001']['原版版本']=raw['本方版本']
        self.original['F002']=self.original['F001']
        self.assertEqual(spec.compare({},self.rows,self.original,a,a)['待办'],['F002'])

    def test_routing(self):
        files=through_four()
        rows=s.parse(files[s.DATA])
        tasks=resources.route(files,rows,{})['任务']
        self.assertEqual(tasks['F002']['等待'],['F001'])
        self.assertFalse(resources.route({},rows,{})['任务'])
        rows['F001']['开发']='完成'
        rows['F002']['人工']=''
        tasks=resources.route({**files,'03 功能开发/联调.md':'测试证据'},rows,{'联调':{'F001':'03 功能开发/联调.md'}})['任务']
        self.assertEqual(tasks['F002']['状态'],'待派发开发')
        self.assertEqual(resources.quorum(files,rows,{})['方式'],'当前AI')
        links=[dict(厂商=x,模型='fixture',连接依据='模拟') for x in ['Codex','OpenAI']]
        self.assertFalse(resources.quorum(files,rows,{'连接':links})['任务包'])
        links.append(dict(厂商='B',模型='fixture',连接依据='模拟'))
        self.assertEqual(len(resources.quorum(files,rows,{'连接':links,'审核方式':'多厂商'})['任务包']),2)
        with self.assertRaises(ValueError):
            resources.quorum(files,rows,{'裁决':{'方案摘要':'stale'}})

    def test_template(self):
        self.assertEqual(len(spec.read_object(TEMPLATE)['原版清单']),1)
        self.assertIn('Playwright（可选界面验收）',checks.environment({s.CODE+'page.html':''})['工具'])

    def test_sql(self):
        c={'合成数据':"CREATE TABLE t(k TEXT);INSERT INTO t VALUES('001');",
           '断言':[{'查询':'select * from t','预期':[['001']]}]}
        self.assertEqual(checks.sql_tests(c),1)
        c['断言'][0]['预期']=[[1]]
        with self.assertRaises(ValueError):
            checks.sql_tests(c)
        c['合成数据']="ATTACH ':memory:' AS extra"
        with self.assertRaises(checks.sqlite3.DatabaseError):
            checks.sql_tests(c)

    @unittest.skipUnless(shutil.which('node'),'无需 Node 的主机')
    def test_node(self):
        with tempfile.TemporaryDirectory() as temp,contextlib.redirect_stderr(io.StringIO()):
            root=Path(temp)
            test=root/'05 测试与验收/unit.test.mjs'
            test.parent.mkdir()
            test.write_text("import test from 'node:test';test('basic',()=>{});")
            self.assertEqual(checks.node_tests(root),1)
            test.write_text('')
            with self.assertRaises(ValueError):
                checks.node_tests(root)
            test.write_text("import test from 'node:test';test.skip('basic',()=>{});")
            with self.assertRaises(ValueError):
                checks.node_tests(root)


class Local(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(os.chdir,Path.cwd())
        os.chdir(d.name)
        self.p=s.folder('P999 夹具')
        Path(s.BOARD_HOLDS).parent.mkdir()
        Path(s.BOARD_HOLDS).write_text('{}')
        self.files=through_seven()
        for name,body in self.files.items():
            path=self.p/name
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(body.encode('utf8'))

    def test_release(self):
        entry=s.CODE+'fixture.py'
        pack=delivery.pack(self.p,self.files,dict(入口=entry,类型='python',文件=[entry]))
        z=Path(pack['包'])
        with self.assertRaises(ValueError):
            delivery.install(z,'0'*64,True)
        hold=self.p/s.HOLD
        hold.write_text('pause')
        with self.assertRaisesRegex(ValueError,'本地项目暂停'):
            delivery.install(z,pack['sha256'],True)
        hold.unlink()
        result=delivery.install(z,pack['sha256'],True)
        self.assertTrue((Path(result['新目录'])/entry).exists())
        with self.assertRaises(FileExistsError):
            delivery.install(z,pack['sha256'],True)
        with ZipFile(z,'a') as out:
            out.writestr('../escape','bad')
        with self.assertRaises(ValueError):
            delivery.install(z,hashlib.sha256(z.read_bytes()).hexdigest(),True)

    def test_invalid_release(self):
        for path in ('../x','dir/../a','a\\b','CON','file.bat:script','/root','a%cmd'):
            with self.assertRaises(ValueError):
                delivery.check_name(path)
        with self.assertRaises(ValueError):
            delivery.pack(self.p,through_four(),{})

    def test_handoff(self):
        one=delivery.handoff(self.p,self.files,'sha','a','first')
        two=delivery.handoff(self.p,self.files,'sha','a','second')
        self.assertFalse(delivery.compare_handoff(one,two)['差异'])
        two['方法']='b'
        self.assertEqual(delivery.compare_handoff(one,two)['差异'],['方法'])

    def test_issue(self):
        config=Path('sample.json')
        config.write_text(json.dumps({'合成数据':'','断言':[{'查询':'select 1','预期':[[1]]}]}))
        with self.assertRaises(ValueError):
            checks.execute('sql',self.p,{},config)
        log=checks.LOG/(self.p.name+'.checks.jsonl')
        log.parent.mkdir(parents=True)
        fingerprint=s.digest(spec.read_object(config))
        log.write_text(json.dumps(dict(类型='sql',输入=fingerprint,结果='未通过'))+'\n')
        self.assertEqual(checks.execute('sql',self.p,self.files,config)['结果'],'通过')
        self.assertEqual(checks.candidate(self.p,dict(适用='a',例外='b',方法='c',撤回='d'))['状态'],'候选')

        (self.p/s.CODE/'fixture.py').write_text('# different')
        with self.assertRaisesRegex(ValueError,'版本改变'):
            checks.candidate(self.p,{})

    def test_cli(self):
        script=ROOT/'.agents/skills/rae-app-build/scripts/workflow.py'
        cmd=[sys.executable,'-B',script,'tasks',self.p.name]
        self.assertIn('下一步',json.loads(subprocess.check_output(cmd)))
        Path(s.BOARD_HOLDS).write_text(json.dumps({'P999':'暂停'}))
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)

    def test_two_checkouts(self):
        script='.agents/skills/rae-app-build/scripts/workflow.py'
        for rel in ('.gitattributes','00 工作台/系统配置/start.py','启动.command','Start.ps1','AGENTS.md','.agents/skills/rae-app-teardown/scripts/load.py'):
            Path(rel).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy(ROOT/rel,rel)
        shutil.copytree(ROOT/Path(script).parent,Path(script).parent,ignore=shutil.ignore_patterns('__pycache__'))
        Path('03 共用资源').mkdir()
        Path('03 共用资源/持续改进.json').write_text('{}')
        def git(*args):
            subprocess.run(['git',*args],check=True,capture_output=True)
        git('init','-q')
        git('add','.')
        git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','-c','commit.gpgsign=false',
            'commit','-qm','isolated records only')
        git('clone','-q','--no-local','.','second')
        cmd=[sys.executable,'-B',script,'handoff',self.p.name,'--client']
        path=Path('first.json').resolve()
        path.write_bytes(subprocess.check_output(cmd+['session-one']))
        call=cmd+['session-two','--input',str(path)]
        result=json.loads(subprocess.check_output(call,cwd='second'))
        self.assertTrue(result['客户端标识变化'])
        self.assertFalse(result['差异'])
        (Path('second')/self.p/'extra.md').write_text('local change')
        changed=subprocess.run(call,cwd='second',capture_output=True)
        self.assertEqual(changed.returncode,1)
        self.assertIn('项目摘要',json.loads(changed.stdout)['差异'])

    def test_asset_change(self):
        resource=Path('03 共用资源/项目模板/a.json')
        resource.parent.mkdir(parents=True)
        resource.write_text('{}')
        data=dict(类型='模板',状态='已验证',名称='A',适用='单测',例外='其他',接口='JSON',许可='测试',
                  版本='1',依赖='无',复验='检查',升级回退='按版本',来源='合成',源码=str(resource),
                  源码摘要=resources.fingerprint(resource),测试=str(resource),测试摘要=resources.fingerprint(resource))
        resources.INDEX.write_text(json.dumps({'T001':data}))
        self.assertTrue(resources.resources(['单测']))
        resource.write_text('changed')
        with self.assertRaises(ValueError):
            resources.resources([])
        data['状态']='已停用'
        resources.INDEX.write_text(json.dumps({'T001':data}))
        self.assertFalse(resources.resources([]))
