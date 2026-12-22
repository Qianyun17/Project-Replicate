"""Check a project working copy or two Git trees. Never run project code."""
import argparse
import shutil
from continuity import REPORT, FIELDS, brief
import hashlib
import json
from pathlib import Path
import re
import subprocess
import stat
from project import BASE, DATA, DOCS, folder, parse, safe, unique

STATE = '00 项目管理/阶段.json'
PLAN = '02 技术设计/开发方案.md'
SCOPE = '01 产品需求/范围与流程.md'
REVIEW = '02 技术设计/多模型审核.json'
TEST = '05 测试与验收/验收记录.md'
PROBE = '02 技术设计/技术验证.md'
STEPS = ['接手','产品理解','方案审核','技术验证','开发联调','独立验收','交付']
# Match unfinished fields and Markdown task markers, not substrings of product names or URLs.
PLACEHOLDER = re.compile(
    r'^[ \t]*(?:[-*+]\s+)?(?:\[ \]\s*)?(?:待填写|待补充|待确认|待审核|待验证|待定|TODO|TBD|FIXME)'
    r'[ \t]*(?:$|[:：]|[。.…]+$)|\A[-—.\s]+\Z', re.I | re.M
)
CODE = '04 程序源码/'
STATIC = ('名称','用途','操作','实现','依赖','验法','方式','模板','模板版本')


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def filled(v, key):
    require(isinstance(v,str) and v.strip() and not PLACEHOLDER.search(v.strip()), '无有效内容 '+key)
    return v.strip()


def doc(files, name, headings=()):
    body=filled(files.get(name),name)
    parts=re.split(r'^## (.+)$',body.replace('\r\n','\n'),flags=re.M)
    values=dict(zip(parts[1::2],parts[2::2]))
    for field in headings:
        filled(values.get(field),name+' / '+field)
    return body


def raw(value):
    return value if isinstance(value, bytes) else value.encode()


def binary_digest(value):
    if isinstance(value, bytes):
        return {"binary-sha256": hashlib.sha256(value).hexdigest()}
    raise TypeError(type(value).__name__)


def content(path, data):
    # Keep every previously readable value (including CRLF) and its digest.
    try:
        return data.decode()
    except UnicodeDecodeError:
        if Path(path).suffix.lower() in BINARY:
            return data
        raise


BINARY = set(".zip .gz .tgz .tar .7z .rar .bz2 .xz .png .jpg .jpeg .gif .webp .ico .bmp .avif .tiff .pdf .woff .woff2 .ttf .otf .mp3 .wav .mp4 .webm .wasm .bin .docx .xlsx .pptx .sqlite .db".split())


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,default=binary_digest).encode()).hexdigest()


def read_json(files,name):
    data=json.loads(files[name],object_pairs_hook=unique)
    require(isinstance(data,dict),name+' 须为对象')
    return data


def scope(files,rows):
    require(rows,'缺功能清单')
    return [doc(files,SCOPE,DOCS[SCOPE]),doc(files,'01 产品需求/原版核对.md',['原版证据','保留修改新增排除','页面与交互','对照样本']),
            {i:{k:r.get(k) for k in STATIC} for i,r in rows.items()}]


def proposal(files,rows):
    return digest([scope(files,rows),doc(files,PLAN,DOCS[PLAN]+['界面方案','模板匹配','任务依赖与分工','验收标准'])])


def review_status():
    """Discover local entry points without reading credentials or invoking a model."""
    found=[cmd for cmd in ('claude','agy','gemini','grok','codex') if shutil.which(cmd)]
    print('本机可见命令（未验证登录、授权或额度）', '、'.join(found) or '无')
    print('先核对当前会话的授权连接与真实调用结果。多厂商可选，未打通直接用当前 AI。')


def reviews(files,rows):
    stamp=proposal(files,rows)
    r=read_json(files,REVIEW)
    require(r.get('方案摘要')==stamp,'方案已变或摘要错误，重新送审')
    mode=r.get('审核方式','多厂商')
    require(mode in ('当前AI','多厂商'),'未知审核方式')
    filled(r['主控依据'],'主控依据')
    require(r['阻塞项']==[] and r['主控裁决']=='通过','主控未放行')
    if mode=='当前AI':
        require(r.get('独立评审',[])==[],'当前 AI 自审请勿混入独立评审')
        for field in ('环境检查','当前AI','发现','依据','处理'):
            filled(r.get(field),field)
        return
    companies=set()
    receipts=set()
    for item in r['独立评审']:
        for field in ('厂商','模型','回执','发现','依据','建议','主控处理','理由'):
            filled(item[field],field)
        require(item['方案摘要']==stamp,'评审版本不一致')
        require(item['主控处理'] in ('采纳','驳回'),'评审意见未处理')
        receipt=item['回执'].strip()
        require(receipt not in receipts,'重复回执')
        receipts.add(receipt)
        company=item['厂商'].strip().casefold().replace(' ','')
        aliases={'gemini':'google','谷歌':'google','claude':'anthropic','grok':'xai','codex':'openai','chatgpt':'openai'}
        companies.add(aliases.get(company,company))
    require(len(companies)>=2,'多厂商模式须有两家独立回执，未打通请按当前AI模式实际自审')


def sources(files):
    return {k:v for k,v in files.items() if k.startswith(CODE) and k!=CODE+'README.md' or k.endswith('.command')}


HOLD = '00 项目管理/暂停.md'
BOARD_HOLDS = '00 工作台/暂停项目.json'


def held(files):
    if HOLD in files:
        return True
    # Recognize the explicit legacy warning. Absence never grants permission.
    note = files.get('00 项目管理/接手核对.md', '')
    return bool(re.search(r'(?m)^\s*(?:用户(?:明确|要求)?|当前状态[：:]\s*)?暂停(?:中|开发)?(?:[。，、,\s]|$)', note))


def paused_projects(raw):
    items = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(items, dict) and all(re.fullmatch(r'[A-Za-z0-9一-鿿][ A-Za-z0-9_一-鿿-]{0,70}', k) and k==k.strip() and v == '暂停'
            for k, v in items.items()), '暂停清单格式错误')
    return items


def paused(name,holds):
    keys={name.casefold()}
    code=name.split()[0].casefold()
    if re.fullmatch(r'p[0-9]+',code):
        keys.add(code)
    return bool(keys & {k.casefold() for k in holds})


def inspect_stage(files,n,legacy=False):
    rows=parse(files.get(DATA,'{}'))
    if n==1:
        return doc(files,'00 项目管理/接手核对.md',['目标与授权','原始资料链接','已有成果与基线','暂停与范围核对'])
    if n==2:
        return scope(files,rows)
    if n==3:
        reviews(files,rows)
        return [proposal(files,rows),files[REVIEW]]
    if n==4:
        return doc(files,PROBE,['输入与命令','阈值与实测','依赖与成本','结论与后备'])
    require(any(v.strip() and not k.endswith(('.md','.json')) for k,v in sources(files).items()) and all(r['开发']=='完成' for r in rows.values()),'开发未完成或没有代码')
    if n==5:
        return [sources(files),doc(files,'03 功能开发/联调.md',['启动入口','主流程','异常恢复'])]
    if n==6:
        for k,r in rows.items():
            require(r['验收']=='通过' and not r['人工'].strip(),k+' 尚有未决事项')
            doc(files,filled(r['证据'],k).split('#')[0])
        return [rows,doc(files,TEST,DOCS[TEST])]
    docs = [doc(files,p,h) for p,h in DOCS.items()]
    # Preserve signatures on deliveries recorded before the review existed.
    if not legacy or REPORT in files:
        docs.append(doc(files, REPORT, FIELDS))
    return docs


def token(files, n, prior, result, legacy=False):
    if not legacy:
        require(not re.search(r'失败|未通过|未达标|未验证|不通过|阻塞|部分通过|未完成|^fail',result,re.I),'失败或未验证不得登记完成')
    return digest([n,prior,inspect_stage(files,n,legacy),filled(result,'阶段结论')])


def progress(files):
    import verified
    if verified.is_current(files):return verified.validate(files)
    state=read_json(files,STATE) if STATE in files else {'完成':[]}
    records=state['完成']
    require(isinstance(records,list) and len(records)<=7,'阶段记录格式错误')
    prior=''
    for n,item in enumerate(records,1):
        expected=token(files,n,prior,item['结论'],legacy=True)
        require(item['阶段']==n and item['摘要']==expected,f'第 {n} 阶段证据已变或顺序错误')
        prior=expected
    return records


def transition(before,after,paused=False):
    if paused or held(before) or held(after):
        require(all(before.get(k) == after.get(k) for k in set(before)|set(after)
                    if k == STATE or not k.startswith('00 项目管理/')),
                '已暂停，仅可同步管理记录，恢复须先单独核实授权')
    import verified
    if verified.is_current(before) or verified.is_current(after):
        return verified.transition(before,after)
    old=progress(before)
    new=progress(after)
    require(len(new)<=len(old)+1 and new[:len(old)]==old[:len(new)],'每次只能通过当前阶段，重做须先退回')
    if len(old) == 6 and len(new) == 7:
        doc(after, REPORT, FIELDS)
    level=min(len(old),len(new))
    changed={p for p in set(before)|set(after) if before.get(p)!=after.get(p)}
    if len(new)<len(old):
        require(changed=={STATE},'退回时只截短阶段记录，另行处理旧产物')
        return len(new)
    for p in changed:
        if p==STATE:
            continue
        if (p.startswith(CODE) and p!=CODE+'README.md') or (p.endswith('.json') and p not in (DATA,REVIEW)):
            require(level>=4,'技术验证前不能提交源码或其他 JSON')
        if p==REVIEW or p==PLAN and after.get(p,'').strip() and '待填写' not in after[p]:
            require(level>=2,'请先完成产品理解')
        if p==PROBE:
            require(level>=3,'技术实验前须完成方案审核')
        if p in sources(before) or p in sources(after) or p.startswith(('05 测试与验收/','03 功能开发/')) and not p.endswith('.md'):
            require(level>=4,'禁止提前编码，须先通过技术验证')
        if not p.endswith(('.md','.json')) and not p.startswith(CODE):
            require(level>=4,'开发前只提交规划资料')
    if level<4 and DATA in after and DATA in changed:
        require(all(r['开发'] in ('待开始','阻塞') and r['验收']=='未验证' for r in parse(after[DATA]).values()),'开发或验收状态提前')
    if level<5 and DATA in changed and DATA in after:
        require(all(r['验收']!='通过' for r in parse(after[DATA]).values()),'进入独立验收后才可标记通过')
    return len(new)


def git(*args):
    return subprocess.check_output(['git',*args])


def snapshot(p,ref=None):
    if ref:
        names=git('ls-tree','-rz','--name-only',ref,'--',str(p)).decode().split('\0')
        return {Path(f).relative_to(p).as_posix():content(f,git('show',ref+':'+f)) for f in names if f}
    files={}
    safe(p)
    for f in p.rglob('*'):
        info = f.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "不跟随项目内符号链接或重定向路径")
        require(f.is_dir() or f.is_file(), "项目含非普通文件")
        if f.is_file() and f.name!='.DS_Store' and '__pycache__' not in f.parts:
            safe(f)
            files[f.relative_to(p).as_posix()]=content(f,f.read_bytes())
    return files


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['status','review','hash','finish','compare'])
    parser.add_argument('name')
    parser.add_argument('args',nargs='*')
    args=parser.parse_args()
    p=folder(args.name)
    safe(Path(BOARD_HOLDS))
    holds = paused_projects(Path(BOARD_HOLDS).read_text(encoding='utf8'))
    on_hold = paused(p.name,holds)
    if args.action=='compare':
        base,head=args.args
        print('完成阶段',transition(snapshot(p,base),snapshot(p,head),on_hold))
        return
    files=snapshot(p)
    if on_hold or held(files):
        print('已暂停，须明确恢复授权。只核对和保留交接记录。')
        if args.action == 'status':
            return
        raise ValueError('暂停中')
    import verified
    if verified.is_current(files):
        require(args.action=='status','6.0 项目用 "00 工作台/系统配置/rae.py" next / run')
        import intake
        print(json.dumps(intake.display(files, verified.verdict(files)),ensure_ascii=False))
        progress(files)
        return
    if args.action=='finish':
        raise ValueError('旧记录仅保留历史，按 6.0 迁移指引复验，不能凭文字 finish')
    if args.action=='review':
        review_status()
        stamp=proposal(files,parse(files[DATA]))
        print(json.dumps({'审核方式':'当前AI','方案摘要':stamp,'环境检查':'待填写',
            '当前AI':'待填写','发现':'待填写','依据':'待填写','处理':'待填写',
            '独立评审':[],'主控依据':'待填写','阻塞项':['待审核'],'主控裁决':'待审核'},
            ensure_ascii=False,indent=2))
        return
    if args.action=='hash':
        print(proposal(files,parse(files[DATA])))
        return
    records=progress(files)
    if len(records)==2:
        review_status()
    if args.action in ('status','finish'):
        brief(Path('.'))
        print('流程审核 · 核对改进适用性、人工原因与复测证据。交付前运行 continuity.py 项目名 --prepare')
    if args.action=='finish':
        step,result=args.args
        n=int(step)
        require(n==len(records)+1 and n<=7,'请按顺序执行')
        stamp=token(files,n,records[-1]['摘要'] if records else '',result)
        records.append({'阶段':n,'结论':result,'摘要':stamp})
        data=json.dumps({'完成':records},ensure_ascii=False,indent=2)+'\n'
        transition(snapshot(p,'HEAD'),{**files,STATE:data})
        safe(p/STATE)
        (p/STATE).write_text(data,encoding='utf8')
        print('已写入本地阶段记录，待审阅同步')
        return
    print('已核对',len(records),'当前工作',STEPS[len(records)] if len(records)<7 else '旧版阶段记录，未认证')
    if len(records)<7:
        inspect_stage(files,len(records)+1)
        print('材料结构齐备，主控仍须核实事实和授权')

if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,TypeError,OSError,subprocess.CalledProcessError) as exc:
        raise SystemExit(f'不推进。请核对 {exc}')
