"""Laper local workspace. Loopback UI. Owner-initiated writing uses the selected subscription."""
import hmac
import threading, argparse, hashlib, json, os, secrets, sqlite3, time, sys
from contextlib import closing
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import assistant, formats, continuity, studio, drawing

HERE=Path(__file__).resolve().parent
home=Path(os.environ.get("LAPER_HOME",Path.home()/"Library/Application Support/Laper A"))
files={'/ideas.js':('ideas.js','text/javascript'),'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/style.css':('style.css','text/css'),'/core.js':('core.js','text/javascript')}
def key():return secrets.token_urlsafe(24)
def sha(v):return hashlib.sha256(v.encode()).hexdigest()
def db():
    c=sqlite3.connect(home/"studio.sqlite",timeout=10)
    c.row_factory=sqlite3.Row
    return c

# macOS releases an advisory lock when the serving process exits, even on a crash.
# The file stays until the database transition is durable.
import fcntl
from contextlib import contextmanager
started=time.monotonic()

def draw_path(ident):
    return home/('.draw-'+sha(ident))

@contextmanager
def drawing_lock(ident):
    path=draw_path(ident)
    with path.open('xb') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            yield
        except BaseException:
            # A handled provider failure already has a final database status.
            with closing(db()) as probe:
                if not probe.execute("select 1 from media where id=? and status='处理中'",(ident,)).fetchone():
                    path.unlink(missing_ok=True)
            raise
        else:
            path.unlink(missing_ok=True)

def draw_state(ident,stamp):
    try:
        with draw_path(ident).open('rb') as handle:
            fcntl.flock(handle,fcntl.LOCK_SH|fcntl.LOCK_NB)
            return 'interrupted'
    except FileNotFoundError:
        expired=time.time()*1000-stamp>=600000 or time.monotonic()-started>=600
        return 'interrupted' if expired else 'legacy'
    except BlockingIOError:
        return 'active'
    except PermissionError:
        return 'denied'
    except OSError:
        return 'unavailable'

def retry_ready(ident,stamp):
    return draw_state(ident,stamp)=='interrupted'

CODEX_MEDIA=assistant.codex_mode and os.getenv('LAPER_MEDIA')=='codex-cli'

def active_media_model():
    if CODEX_MEDIA:return assistant.writer.MODEL
    value=getattr(drawing.provider,'ART_MODEL',None)
    return value if isinstance(value,str) and value and value.strip()==value else None

def media_terms():
    model=active_media_model()
    if not model:
        raise ValueError('未核实绘图模型，未发起生成')
    if drawing.provider.SETTINGS.get('useG1Credits') is not False:
        raise ValueError('额外积分设置已变，未发起生成。请重新核对订阅设置')
    return dict(model=model,requests=1,extraCreditLimit=0,subscriptionDebit=None)

# Queue only the subscription calls. The media row and its advisory lock
# remain visible while waiting, but no SQLite write transaction is held.
media_slots=threading.Condition()
waiting=[]
running=set()

def queue_position(ident):
    with media_slots:
        if ident in waiting:return waiting.index(ident)+1
        if ident in running:return 0

def generate_media(c,ident,prompt,model,inputs):
    with media_slots:
        if len(waiting)>=20:raise ValueError('本机等待队列已满，未发送。请稍后手动重试')
        waiting.append(ident)
        try:
            ready=media_slots.wait_for(lambda:waiting[0]==ident and len(running)<2,timeout=300)
            if not ready:raise ValueError('本机排队超时，未发送。请核对后手动重试')
            running.add(ident)
        finally:
            waiting.remove(ident)
            media_slots.notify_all()
    try:
        if model!=media_terms()['model']:raise ValueError('模型已变化，未发送')
        row=c.execute("""select m.rev,d.rev from media m join docs d on d.id=m.pid
            where m.id=? and m.status='处理中'""",(ident,)).fetchone()
        if not row or row[0]!=row[1]:raise ValueError('项目版本已变化，未发送。请重开后核对')
        for item in inputs:
            if item and not c.execute("select 1 from media where id=? and chosen=1 and status='完成'",(item['id'],)).fetchone():
                raise ValueError('选用素材已变化，未发送。请重新核对')
        if CODEX_MEDIA:
            return assistant.writer.generate(prompt)
        return drawing.provider.generate(prompt,model)
    finally:
        with media_slots:
            running.remove(ident)
            media_slots.notify_all()

def record_meter(c,pid,kind,receipt):
    # Only completed local results. Do not infer charges or backfill old rows.
    total=receipt.get('totalTokens')
    if type(total) is not int or not 0<=total<=2**31-1:total=None
    c.execute('insert into token_usage values(?,?,?,?,?)',
              (pid,time.time(),kind,receipt.get('model'),total))

def usage_report(c,pid):
    from datetime import date
    start=date.today().replace(day=1)
    end=date(start.year+(start.month==12),start.month%12+1,1)
    period=(int(time.mktime(start.timetuple())),int(time.mktime(end.timetuple())))
    # Old local comparison rows contained the entire skill route. Other routes
    # can include S16 alongside a genuine subscription-backed request.
    counts=c.execute("""select count(*),coalesce(sum(pid=?),0) from usage
        where stamp>=? and stamp<? and skills not in ('S16','S00,S16,S15')""",(pid,*period)).fetchone()
    media=[]
    for row in c.execute("""select kind,status,count(*) as total,sum(pid=?) as project
        from media where stamp>=? and stamp<? and kind in ('场景图','分镜图','生成动画','镜头图','角色形象','各角度图','试镜')
        group by kind,status order by kind,status""",(pid,period[0]*1000,period[1]*1000)):
        item=dict(row)
        if item['status'] not in ('完成','处理中','失败','结果未知','已取消','排队中'):
            item['status']='状态待核'
        media.append(item)
    meters=[dict(row) for row in c.execute("""select kind,model,count(tokens) as known,
        count(*)-count(tokens) as missing,sum(tokens) as tokens from token_usage
        where pid=? and stamp>=? and stamp<? group by kind,model order by kind,model""",(pid,*period))]
    return dict(meters=meters,start=start.isoformat(),end=end.isoformat(),total=counts[0],project=counts[1],
                media=media,model=active_media_model(),extraCredits=drawing.provider.SETTINGS.get('useG1Credits'))

def setup():
    os.umask(0o077)
    home.mkdir(parents=True,exist_ok=True,mode=0o700)
    with closing(db()) as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists browser_sessions(digest text primary key, expires integer not null);
        create table if not exists docs(id primary key, rev integer, body, updated);
        create table if not exists project_creations(request_id text primary key, fingerprint text not null, pid text not null);
        create table if not exists history(pid, rev integer, body, label, stamp, primary key(pid,rev));
        create table if not exists history_meta(pid,rev integer,author text,description text,revision integer,primary key(pid,rev));
        create table if not exists members(id primary key, pid, name, role, token unique, canexport integer);
        create table if not exists member_versions(mid text primary key,version integer not null);
        create trigger if not exists bump_member_version after update of role,canexport on members
        begin
            insert into member_versions(mid,version) values(new.id,1)
            on conflict(mid) do update set version=version+1;
        end;
        create trigger if not exists remove_member_version after delete on members
        begin
            delete from member_versions where mid=old.id;
        end;
        create table if not exists profiles(principal text primary key,nickname text,bio text,joined integer);
        create table if not exists titles(pid text,principal text,title text,primary key(pid,principal));
        create table if not exists access_type(mid text primary key,kind text);
        create table if not exists local_people(mid text primary key,person_id text not null);
        create trigger if not exists remove_person_ref after delete on members
        begin
            delete from local_people where mid=old.id;
        end;
        create table if not exists product_drafts(pid text primary key,version integer,category text,message text);
        create table if not exists reader_copies(id text primary key,pid text,ep text,rev integer,stamp integer,title text,episode text,body text,types text,liked integer,unique(pid,ep,rev));
        create table if not exists reader_notes(id text primary key,copy text,message text);
        create table if not exists project_links(pid text primary key,mid text unique not null);
        create trigger if not exists clear_project_link after delete on members
        begin delete from project_links where mid=old.id; end;
        create table if not exists sharing(pid text primary key,restricted integer);
        create table if not exists usage(pid,stamp,skills);
        create table if not exists token_usage(pid text,stamp real,kind text,model text,tokens integer);
        create index if not exists meter_period on token_usage(pid,stamp);
        create table if not exists motion_layers(asset primary key,scale text,shot text,video text);
        create table if not exists drawing_receipts(asset primary key,receipt);
        create table if not exists video_board(asset primary key,board text);
        create table if not exists media_anchor(asset primary key,previous text);
        create table if not exists cast_views(asset primary key,angle text);
        create table if not exists draw_retry(asset primary key,previous text unique);
        create table if not exists media_errors(asset primary key,reason);
        create table if not exists media(id primary key,pid,ep,reel,rev integer,stamp integer,kind,status,suffix,output blob,chosen integer);
        create trigger if not exists drop_motion after delete on media begin
            delete from motion_layers where asset=old.id;
        end;

        create index if not exists media_by_project on media(pid,ep,stamp);
        """)
def validate(p):
    if not p.get('title','').strip() or not isinstance(p.get('episodes'),list) or not p['episodes']: raise ValueError("请保留项目名及至少一集")
    film=p.get('cinema') or {}
    if p.get('mode')=='Cinema':
        if not isinstance(film,dict) or film.get('resolution','720p') not in ('720p','1080p'):
            raise ValueError('请在影片参数中选择 720p 或 1080p')
        if film.get('scale','16:9') not in ('16:9','9:16','1:1'):raise ValueError('请核对影片画幅')
    places=p.get('places',[])
    if not isinstance(places,list):raise ValueError('地点列表格式错误')
    place_ids=set()
    for place in places:
        key=place.get('id') if isinstance(place,dict) else None
        if not isinstance(key,str) or not key.strip() or key in place_ids:
            raise ValueError('地点编号无效或重复，请重新打开并核对地点')
        place_ids.add(key)
    chapters=p.get('chapters',[])
    keys={item['id'] for item in chapters}
    if len(keys)!=len(chapters):raise ValueError('重复章节')
    for item in chapters:
        if not item['title'].strip() or not isinstance(item['body'],str):raise ValueError('章节格式错误')
        for group in ('choices','cards'):
            if len({x['id'] for x in item[group]})!=len(item[group]):raise ValueError('重复的候选或分支')
        if any(x['to'] not in keys or not x['label'].strip() for x in item['choices']):raise ValueError('分支目标或标签无效')
    ids=set()
    for ep in p['episodes']:
        key=ep.get('id') if isinstance(ep,dict) else None
        if not isinstance(key,str) or not key.strip() or key!=key.strip() or key.startswith('\ufeff') or key.endswith('\ufeff') or '/' in key or key in ids:
            raise ValueError('分集编号无效或重复，请保留草稿并核对分集')
        if not isinstance(ep.get('title'),str) or not ep['title'].strip() or not isinstance(ep.get('text'),str):raise ValueError('无效的分集')
        if not isinstance(ep.get('shots',[]),list):raise ValueError('分集镜头列表格式错误')
        ids.add(ep['id'])
        for reel in ep.get('reels',[]):
            if 'storyShots' not in reel:continue
            shots=reel['storyShots']
            if not isinstance(shots,list):raise ValueError('文字镜头列表格式错误')
            seen=set()
            for shot in shots:
                if not isinstance(shot,dict) or not isinstance(shot.get('id'),str) or not shot['id'] or shot['id'] in seen:
                    raise ValueError('镜头编号无效或重复')
                if not isinstance(shot.get('text'),str) or not shot['text'].strip():raise ValueError('请补齐镜头内容')
                seen.add(shot['id'])
            if reel.get('story')!='\n'.join(s['text'] for s in shots):raise ValueError('镜头顺序与分镜文字不符')
    if len(json.dumps(p,ensure_ascii=False).encode())>12000000:raise ValueError("文档超过本机版本库单次限制，请缩减附件")
def row(c,pid):
    x=c.execute('select * from docs where id=?',(pid,)).fetchone()
    if not x:raise ValueError("找不到项目")
    return x
def snapshot(x):
    return dict(doc=json.loads(x['body']),rev=x['rev'],stamp=x['updated'])
def change(c,pid,rev,p,label='',author='作者'):
    validate(p)
    body=json.dumps(p,ensure_ascii=False)
    ts=int(time.time()*1000)
    if not rev:c.execute("insert into docs values(?,?,?,?)",(pid,1,body,ts))
    else:
        changed=c.execute('update docs set rev=rev+1,body=?,updated=? where id=? and rev=?',(body,ts,pid,rev))
        if changed.rowcount!=1:raise RuntimeError('有更新的版本，当前更改未覆盖新稿。请保留草稿并刷新比较。')
    c.execute('insert into history values(?,?,?,?,?)',(pid,rev+1,body,label,ts))
    c.execute('insert into history_meta values(?,?,?,?,0)',(pid,rev+1,author,''))
    return dict(id=pid,rev=rev+1,stamp=ts)

@contextmanager
def writing_request(pid,req):
    if req.get('skill')=='S16':
        yield
        return
    scope=[pid,req['rev'],req.get('novel'),req.get('ep'),req.get('skill'),req.get('scope'),
           req.get('selection') or '',bool(req.get('useAdvisor')),req.get('ref') or '',
           req['question'].strip()]
    path=home/('.ask-'+sha(json.dumps(scope,sort_keys=True)))
    with path.open('ab') as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if not os.path.samestat(path.stat(),os.fstat(handle.fileno())):
                raise FileNotFoundError
        except (BlockingIOError,FileNotFoundError):
            raise RuntimeError('另一窗口正在处理相同请求，请核对会话后再试') from None
        try:
            yield
        finally:
            path.unlink(missing_ok=True)

def review_space(c,req,pid,doc):
    action=req['action']
    if action=='suggestionDraft':
        draft=c.execute('select * from product_drafts where pid=?',(pid,)).fetchone()
        return dict(draft) if draft else dict(version=0,category='功能建议',message='')
    if action=='saveSuggestion':
        message=req.get('message')
        category=req.get('category')
        if category not in ('功能建议','问题报告','使用体验') or not isinstance(message,str) or not 1<=len(message.strip())<=3000:
            raise ValueError('请填写 1 至 3000 字的建议')
        version=req.get('version')
        if type(version)!=int or version<0:raise ValueError('请重新读取草稿')
        if not version:
            result=c.execute('insert or ignore into product_drafts values(?,1,?,?)',(pid,category,message))
        else:
            result=c.execute('update product_drafts set category=?,message=?,version=version+1 where pid=? and version=?',(category,message,pid,version))
        if result.rowcount!=1:raise RuntimeError('其他窗口已保存建议，请先保留当前文字，再重新打开')
        return dict(version=version+1)
    if action=='readerList':
        return [dict(r) for r in c.execute('select id,title,episode,ep,rev,stamp,liked from reader_copies where pid=? order by rowid desc',(pid,))]
    if action=='keepReader':
        if req.get('rev')!=doc['rev']:raise RuntimeError('原稿已更新，请重新预览')
        data=json.loads(doc['body'])
        part=next((x for x in data['episodes'] if x['id']==req.get('ep')),None)
        if not part:raise ValueError('找不到选中的分集')
        types={k:v for k,v in part.get('types',{}).items() if k.isdecimal() and v in ('Scene Heading','Action','Character','Parenthetical','Dialogue','Transition','Subtitle')}
        import re
        parts=re.split(r'\r\n?|\n',part['text'])
        body='\n'.join('' if part.get('types',{}).get(str(i))=='Annotation' or line.lstrip().startswith('//') else line for i,line in enumerate(parts))
        ref=key()
        result=c.execute('insert or ignore into reader_copies values(?,?,?,?,?,?,?,?,?,0)',
            (ref,pid,part['id'],doc['rev'],int(time.time()*1000),data['title'],part['title'],body,json.dumps(types)))
        if not result.rowcount:raise RuntimeError('这一版已保留，请从本机预览列表打开')
        return dict(id=ref)
    ref=req['copy']
    item=c.execute('select * from reader_copies where pid=? and id=?',(pid,ref)).fetchone()
    if not item:raise ValueError('阅读快照已移除')
    if action=='readCopy':
        reviews=[dict(x) for x in c.execute('select id,message from reader_notes where copy=? order by rowid',(ref,))]
        return dict(id=ref,ep=item['ep'],title=item['title'],episode=item['episode'],body=item['body'],types=json.loads(item['types']),rev=item['rev'],liked=bool(item['liked']),notes=reviews)
    if action=='readerLike':
        if type(req.get('liked'))!=bool:raise ValueError('无效的标记')
        c.execute('update reader_copies set liked=? where id=?',(req['liked'],ref))
    elif action=='readerNote':
        text=req.get('message')
        if not isinstance(text,str) or not 1<=len(text.strip())<=1500:raise ValueError('请填写 1 至 1500 字的反馈')
        c.execute('insert into reader_notes values(?,?,?)',(key(),ref,text.strip()))
    elif action=='removeReaderNote':
        c.execute('delete from reader_notes where copy=? and id=?',(ref,req['note']))
    elif action=='removeReader':
        c.execute('delete from reader_notes where copy=?',(ref,))
        c.execute('delete from reader_copies where id=?',(ref,))
    else:raise ValueError('无效的本机操作')
    return dict(saved=True)

def public_search(query,language):
    """Only a manually supplied public term goes to the fixed search service."""
    import http.client,urllib.parse,html,re
    if language not in ('zh','en') or not isinstance(query,str) or not 1<=len(query.strip())<=100 or not query.isprintable():
        raise ValueError('请填写 1 至 100 字的公开关键词')
    host=language+'.wikipedia.org'
    params=urllib.parse.urlencode(dict(action='query',list='search',srsearch=query.strip(),srlimit=5,srprop='snippet',format='json',formatversion=2))
    conn=http.client.HTTPSConnection(host,timeout=8)
    try:
        conn.request('GET','/w/api.php?'+params,headers={'User-Agent':'LaperLocalResearch/1.0 (interactive local knowledge lookup)'})
        response=conn.getresponse()
        if response.status!=200:raise ValueError()
        raw=response.read(512001)
        if len(raw)>512000:raise ValueError()
        rows=json.loads(raw)['query']['search']
        items=[]
        for row in rows[:5]:
            if type(row.get('pageid'))!=int or row['pageid']<=0:continue
            text=html.unescape(re.sub('<[^>]*>','',row['snippet'])).strip()
            if not text or not isinstance(row['title'],str):continue
            items.append(dict(title=row['title'][:256],excerpt=text[:600],url='https://'+host+'/?curid='+str(row['pageid'])))
        return dict(items=items)
    except (OSError,http.client.HTTPException,KeyError,TypeError,ValueError,AttributeError):
        raise ValueError('无法取得公开来源，可重试或改用本地知识库。没有写入资料。') from None
    finally:conn.close()

def project_link(c,pid):
    if c.execute('select 1 from sharing where pid=? and restricted=1',(pid,)).fetchone():
        raise ValueError('仅指定成员可访问时，项目链接已暂停')
    current=c.execute("""select m.id,m.token,m.role,m.canexport from project_links l
        join members m on l.mid=m.id and l.pid=m.pid where l.pid=?""",(pid,)).fetchone()
    mid=current['id'] if current else key()
    # The database contains only the digest. The local key stays outside exports.
    path=home/'.project-link-key'
    if not path.exists():
        if c.execute('select 1 from project_links limit 1').fetchone():
            raise ValueError('项目链接密钥缺失，请恢复本机密钥或撤回旧固定链接')
        with path.open('xb') as f:
            f.write(secrets.token_bytes(32))
    seed=path.read_bytes()
    if len(seed)!=32:raise ValueError('本机链接密钥损坏')
    code=hmac.digest(seed,('project-link:'+pid+':'+mid).encode(),'sha256').hex()
    if current:
        if not secrets.compare_digest(current['token'],sha(code)):
            raise ValueError('固定链接与本机密钥不匹配，请先核实备份')
    else:
        c.execute('insert into members values(?,?,?,?,?,?)',(mid,pid,'项目固定链接','view',sha(code),0))
        c.execute('insert into access_type values(?,?)',(mid,'link'))
        c.execute('insert into project_links values(?,?)',(pid,mid))
    return dict(member=mid,code=code,role=current['role'] if current else 'view',
                canexport=bool(current and current['canexport']))

def dispatch(c,req,owner,token,*,access_digest=None):
    digest=access_digest or sha(token)
    a=req["action"]
    pid=req.get("id","")
    access=None if owner else c.execute('select * from members where token=?',(digest,)).fetchone()
    if not owner and not access:raise PermissionError("本机访问凭证无效或已撤回，请从启动器进入")
    role='owner' if owner else access['role']
    principal='owner' if owner else access['id']
    if not owner:
        mode=c.execute('select restricted from sharing where pid=?',(access['pid'],)).fetchone()
        if mode and mode[0] and not c.execute("select 1 from access_type where mid=? and kind='person'",(principal,)).fetchone():
            raise PermissionError('仅指定成员可进入')
    if a=='list':
        rows=c.execute('select * from docs order by updated desc')
        return dict(role=role,writingProvider=assistant.provider,writingModel=assistant.writer.MODEL,writingExtraCredits=drawing.provider.SETTINGS.get("useG1Credits"),mediaModel=active_media_model(),
                    mediaLimits=media_terms() if owner and active_media_model() and drawing.provider.SETTINGS.get('useG1Credits') is False else None,skills=assistant.catalog(),formats=formats.FORMATS,columns=formats.COLUMNS,items=formats.ITEMS,types=formats.TYPES,
                    projects=[dict(id=x['id'],title=json.loads(x['body'])['title'],updated=x['updated'],rev=x['rev']) for x in rows if owner or x['id']==access['pid']])
    if a=='extract' and owner:
        try:return dict(text=formats.reference_text(req['filename'],req['data']))
        except (ValueError,UnicodeError):raise
        except Exception:raise ValueError('无法读取参考文件，请核实格式与内容') from None
    def byline():
        profile=c.execute('select nickname from profiles where principal=?',(principal,)).fetchone()
        return profile[0] if profile else ('作者' if owner else access['name'])
    if a=='create' and owner:
        request_id=req.get('createId')
        if request_id is None:return change(c,key(),0,req['doc'],'建立项目',byline())
        if not isinstance(request_id,str) or not 1<=len(request_id)<=100:raise ValueError('建稿请求编号无效')
        fingerprint=sha(json.dumps(req['doc'],sort_keys=True,ensure_ascii=False))
        if not c.in_transaction:c.execute('begin immediate')
        prior=c.execute('select fingerprint,pid from project_creations where request_id=?',(request_id,)).fetchone()
        if prior:
            if prior[0]!=fingerprint:raise RuntimeError('请求内容已变化，请核对项目列表')
            found=c.execute('select rev,updated from docs where id=?',(prior[1],)).fetchone()
            if not found:raise RuntimeError('项目已移除，请重新建稿')
            return dict(id=prior[1],rev=found[0],stamp=found[1])
        result=change(c,key(),0,req['doc'],'建立项目',byline())
        c.execute('insert into project_creations values(?,?,?)',(request_id,fingerprint,result['id']))
        return result
    if a=='fdx' and owner:return formats.import_fdx(req["text"])
    if not owner and pid!=access['pid']:raise PermissionError("未获该项目权限")
    x=row(c,pid)
    if a=='open':return dict(**snapshot(x),role=role,canexport=owner or bool(access["canexport"]),calls=c.execute("select count(*) from usage where pid=? and skills not in ('S16','S00,S16,S15')",(pid,)).fetchone()[0] if owner else None)
    if a in ["saveSuggestion","keepReader","readerNote","readerLike","removeReaderNote","removeReader","readerList","suggestionDraft","readCopy"]:
        if not owner:raise PermissionError('仅所有者可访问本机预览和建议草稿')
        return review_space(c,req,pid,x)
    if a=='publicSearch':
        if not owner:raise PermissionError('仅所有者可联网查询')
        return public_search(req['query'],req['language'])
    if a=='mediaQuote':
        if not owner:raise PermissionError('仅项目所有者可查媒体请求')
        if type(req.get('rev'))!=int or req['rev']!=x['rev']:raise RuntimeError('稿件已变，请刷新后核对')
        if req['kind'] not in ('场景图','分镜图','沿用场景取景','生成动画','镜头图','角色形象','各角度图','试镜'):raise ValueError('未知的制作任务')
        ep=next((e for e in json.loads(x['body'])['episodes'] if e['id']==req['ep']),None)
        if not ep:raise ValueError('分集已变化')
        if req['kind'] in drawing.CAST:
            drawing.cast_source(json.loads(x['body']),req['reel'])
        elif req['kind']=='镜头图':
            shot=drawing.shot_source(ep,req['reel'])
            drawing.prepare(shot,req['kind'])
        elif not ep or not any(r['id']==req['reel'] for r in ep.get('reels',[])):raise ValueError('卷或分集已变化')
        source_kind={'沿用场景取景':'场景图','生成动画':'分镜图'}.get(req['kind'])
        if source_kind:
            selected=c.execute("select id from media where pid=? and ep=? and reel=? and kind=? and status='完成' and suffix='png' and chosen=1",
                               (pid,ep['id'],req['reel'],source_kind)).fetchone()
            if not selected or req.get('asset')!=selected['id']:raise RuntimeError('选用素材已变，请重新核对')
        elif req.get('asset') is not None:raise ValueError('当前任务不接受选用素材')
        return dict(**media_terms(),**({'scale':shot['scale']} if req['kind']=='镜头图' else {}),asset=req.get('asset'),kind=req['kind'],reel=req['reel'],ep=req['ep'],rev=x['rev'],checkedAt=int(time.time()*1000))
    if a=='quota':
        if not owner:raise PermissionError('仅本机所有者可查订阅额度')
        from gemini_provider import account_quota
        return account_quota()
    if a=='meterLog':
        if not owner:raise PermissionError('仅本机所有者可查用量明细')
        group=req.get('group','all')
        cursor=req.get('before')
        if group not in ('all','writing','media') or (cursor is not None and (type(cursor) is not int or not 0<cursor<2**63)):
            raise ValueError('用量筛选或页码无效')
        sql='select rowid,stamp,kind,model,tokens from token_usage where pid=?'
        args=[pid]
        if cursor is not None:
            sql+=' and rowid<?'
            args.append(cursor)
        if group=='writing':sql+=" and kind='写作'"
        if group=='media':sql+=" and kind in ('场景图','分镜图','镜头图','生成动画','角色形象','各角度图','试镜')"
        data=[dict(row) for row in c.execute(sql+' order by rowid desc limit 21',args)]
        return dict(rows=data[:20],next=data[19]['rowid'] if len(data)>20 else None)
    if a in ('usage','billing'):
        if not owner:raise PermissionError('仅本机所有者可查完整统计')
        report=usage_report(c,pid)
        if a=='billing':
            # This build has no payment processor. Provider plans are independent.
            report['workspace']=dict(mode='local',paymentService=False,
                projects=c.execute('select count(*) from docs').fetchone()[0],
                skills=len(assistant.catalog()),formats=list(formats.FORMATS))
        return report
    if a=='deleteProfile':
        if req.get('confirmation')!='删除本机资料':raise ValueError('确认文字不匹配')
        c.execute('delete from titles where principal=?',(principal,))
        c.execute('delete from profiles where principal=?',(principal,))
        return dict(removed=True)
    if a in ('profile','setProfile','setTitle'):
        c.execute('insert or ignore into profiles values(?,?,?,?)',(principal,'作者' if owner else access['name'],'',int(time.time()*1000)))
        if a=='setProfile':
            nickname=req['nickname'].strip()
            if not nickname or len(nickname)>80:raise ValueError('请填写昵称，最多80字')
            if not isinstance(req['bio'],str) or len(req['bio'])>500:raise ValueError('简介最多500字，请缩短后再保存')
        if a=='setTitle' or (a=='setProfile' and 'title' in req):
            if not isinstance(req['title'],str) or len(req['title'])>60:raise ValueError('创作头衔最多60字，请缩短后再保存')
            c.execute('insert or replace into titles values(?,?,?)',(pid,principal,req['title']))
        if a=='setProfile':
            c.execute('update profiles set nickname=?,bio=? where principal=?',(nickname,req['bio'],principal))
        profile=dict(c.execute('select nickname,bio,joined from profiles where principal=?',(principal,)).fetchone())
        title=c.execute('select title from titles where pid=? and principal=?',(pid,principal)).fetchone()
        return dict(**profile,title=title[0] if title else '',role=role)
    if a=='layout':
        return formats.layout(formats.lines(req['episode']),{'style':req['episode']['format']})
    if a=='poll':return dict(rev=x['rev'],role=role,canexport=owner or bool(access['canexport']))
    if a=='assets':
        scope=req.get('scope','episode')
        if scope not in ('project','episode'):raise ValueError('请选择任务范围')
        where,args=("pid=?",(pid,)) if scope=='project' else ("pid=? and ep=?",(pid,req['ep']))
        rows=[dict(r) for r in c.execute("select id,ep,reel,rev,stamp,kind,status,suffix,length(output) bytes,chosen,(select previous from draw_retry where asset=media.id) retryOf,(select board from video_board where asset=media.id) board,(select previous from media_anchor where asset=media.id) anchor,(select reason from media_errors where asset=media.id) reason from media where "+where+" order by rowid desc",args)]
        for task in rows:
            if task['kind']=='各角度图':
                view=c.execute('select angle from cast_views where asset=?',(task['id'],)).fetchone()
                task['angle']=view[0] if view else None
            if task['kind'] in (*drawing.KINDS,'生成动画','镜头图','角色形象','各角度图','试镜') and task['status']=='处理中':
                task['lockState']=draw_state(task['id'],task['stamp'])
                if task['lockState']=='active':task['queuePosition']=queue_position(task['id'])
                task['retryReady']=task['lockState']=='interrupted'
        return rows
    def authorize_download(edit_required=False):
        if owner:return
        allowed=c.execute('''
            select m.role from members m
            left join sharing s on s.pid=m.pid
            left join access_type t on t.mid=m.id
            where m.id=? and m.pid=? and m.token=? and m.canexport=1
              and (coalesce(s.restricted,0)=0 or t.kind='person')
        ''',(principal,pid,digest)).fetchone()
        if not allowed or (edit_required and allowed['role']!='edit'):
            raise PermissionError('下载权限已变更')
    if a=='asset' and (owner or access["canexport"]):
        item=c.execute("select output,suffix from media where pid=? and id=? and status='完成'",(pid,req["asset"])).fetchone()
        if not item:raise ValueError("找不到已完成的任务")
        authorize_download()
        return item["suffix"],item["output"]
    if a=='export' and (owner or access["canexport"]):
        if req['rev']!=x['rev']:raise RuntimeError('版本已变，请核实导出范围')
        result=formats.export(json.loads(x['body']),req)
        authorize_download()
        return result
    if role not in ('owner','edit'):raise PermissionError("只读或禁止导出")
    if a=='cutVideo':
        authorize_download(edit_required=True)
        if req.get('rev')!=x['rev']:raise RuntimeError('版本已变，请重新核对')
        ids=req.get('episodes')
        scene=req['scene']
        raw=studio.montage(json.loads(x['body']),ids,scene,req.get('aspect','16:9'),req.get('timed',False))
        if not c.in_transaction:c.execute('begin immediate')
        authorize_download(edit_required=True)
        if row(c,pid)['rev']!=x['rev']:raise RuntimeError('合成期间稿件已变，请重新核对')
        kind='场景视频' if scene else '预告片'
        c.execute("insert into media values(?,?,?,?,?,?,?,'完成','mp4',?,0)",
                  (key(),pid,ids[0],'',x['rev'],int(time.time()*1000),kind,raw))
        return 'mp4',raw
    if a=='poster':
        authorize_download(edit_required=True)
        result=studio.project_poster(req['title'],req['caption'],req['ratio'],req['palette'])
        authorize_download(edit_required=True)
        return dict(image=result)
    if a=='ideaImage':
        import base64,io
        from PIL import Image
        try:
            mime,encoded=req['data'].split(',',1)
            expected={'data:image/png;base64':'PNG','data:image/jpeg;base64':'JPEG','data:image/webp;base64':'WEBP','data:image/gif;base64':'GIF'}[mime]
            buf=base64.b64decode(encoded,validate=True)
            if not 0<len(buf)<=2400000:raise ValueError()
            with Image.open(io.BytesIO(buf)) as im:
                if im.format!=expected or im.width*im.height>18000000:raise ValueError()
                im.verify()
            with Image.open(io.BytesIO(buf)) as im:im.load()
        except (KeyError,ValueError,TypeError,AttributeError,OSError,SyntaxError,Image.DecompressionBombError):
            raise ValueError('参考图损坏、格式不符或尺寸过大，请重新选择')
        return dict(valid=True)
    if a=='choose':
        item=c.execute("select ep,reel,kind from media where pid=? and id=? and status='完成'",(pid,req['asset'])).fetchone()
        if not item:raise ValueError("请选用已完成的素材")
        origin=next((ep for ep in json.loads(x['body'])['episodes'] if ep['id']==item['ep']),None)
        if item['kind'] in drawing.CAST:
            if not origin:raise ValueError('原分集已移除')
            drawing.cast_source(json.loads(x['body']),item['reel'])
        elif item['kind']=='镜头图':
            drawing.shot_source(origin,item['reel'])
        elif not origin or (item['reel'] and not any(r['id']==item['reel'] for r in origin['reels'])):
            raise ValueError('原分集或卷已移除，历史素材仅可查看或下载')
        sql="update media set chosen=(id=?) where pid=? and ep=? and reel=? and kind=?"
        params=(req['asset'],pid,*tuple(item))
        if item['kind']=='各角度图':
            # NULL groups legacy images without clearing a known view.
            sql+=" and (select angle from cast_views where asset=media.id) is (select angle from cast_views where asset=?)"
            params+=(req['asset'],)
        c.execute(sql,params)
        return dict(selected=req['asset'])
    if a=='draw':
        if not owner:raise PermissionError('仅所有者可使用本机订阅绘图')
        if type(req.get('rev'))!=int or req['rev']!=x['rev']:raise RuntimeError('稿件已变，请重新核对')
        kind=req['kind']
        if req.get('model')!=media_terms()['model']:raise RuntimeError('请重新核对绘图模型')
        ep=next((e for e in json.loads(x['body'])['episodes'] if e['id']==req['ep']),None)
        cast=kind in drawing.CAST
        if not ep:raise ValueError('分集已变化')
        reels=([drawing.cast_source(json.loads(x['body']),req['reel'])] if cast else
               [drawing.shot_source(ep,req['reel'])] if kind=='镜头图' else
               [r for r in ep['reels'] if r['id']==req['reel']] if ep else [])
        if len(reels)!=1 or not req['reel']:raise ValueError('请核对分集与卷')
        reel=reels[0]
        scene=None
        if cast:
            if 'sceneAsset' in req:raise ValueError('人物任务不接受场景图')
            scale,prompt=drawing.cast_prompt(reel,kind,req)
            reel=dict(id=reel['id'],scale=scale)
        elif 'sceneAsset' in req:
            if kind!='分镜图':raise ValueError('只有分镜图可引用场景图')
            scene=c.execute("""select id,output from media where pid=? and ep=? and reel=?
                and kind='场景图' and chosen=1 and status='完成' and suffix='png'""",
                (pid,ep['id'],reel['id'])).fetchone()
            if not scene or scene['id']!=req['sceneAsset']:
                raise RuntimeError('本卷选用的场景图已变，未提交，请重新核对')
            prompt=drawing.framing_prompt(reel,scene['output'])
        else:
            prompt=drawing.prepare(reel,kind)
        ident=req['task']
        if not isinstance(ident,str) or len(ident)!=36 or not ident.isascii() or not ident.replace('-','').isalnum():
            raise ValueError('无效的绘图任务号')
        pending=c.execute('''select m.id,m.stamp,v.angle from media m left join cast_views v on v.asset=m.id
            where m.pid=? and m.ep=? and m.reel=? and m.kind=? and m.status='处理中' ''',
            (pid,ep['id'],reel['id'],kind)).fetchall()
        for item in pending:
            if not retry_ready(item['id'],item['stamp']):
                raise RuntimeError('任务已提交，请查看任务记录')
            if kind=='各角度图' and item['angle'] and item['angle']!=req.get('angle'):
                continue
            c.execute("update media set status='结果未知' where id=?",(item['id'],))
        if c.execute("select 1 from media where id=?",(ident,)).fetchone():
            raise RuntimeError('任务已提交，请查看任务记录')
        # Legacy views have no angle. Keep their unknown-result warning for every angle.
        previous=c.execute('''select m.id,m.status from media m left join cast_views v on v.asset=m.id
            where m.pid=? and m.ep=? and m.reel=? and m.kind=? and (v.angle is null or v.angle=?)
            and not exists (select 1 from draw_retry r where r.previous=m.id)
            order by m.rowid desc limit 1''',(pid,ep['id'],reel['id'],kind,req.get('angle') if kind=='各角度图' else None)).fetchone()
        if 'retryTarget' in req and (not previous or previous['id']!=req['retryTarget'] or previous['status'] not in ('失败','结果未知')):
            raise RuntimeError('原任务已有变化，请刷新任务记录')
        unknown=previous['id'] if previous and previous['status']=='结果未知' else None
        if req.get('retryOf')!=unknown:
            raise RuntimeError('上次任务状态已变，未提交。请查任务记录并重新确认')
        if unknown:
            c.execute("insert into draw_retry values(?,?)",(ident,unknown))
        c.execute("insert into media values(?,?,?,?,?,?,?,'处理中',null,null,0)",
                  (ident,pid,ep['id'],reel['id'],x['rev'],int(time.time()*1000),kind))
        if kind=='各角度图':
            c.execute('insert into cast_views values(?,?)',(ident,req['angle']))
        if scene:c.execute('insert into media_anchor values(?,?)',(ident,scene['id']))
        with drawing_lock(ident):
            c.commit()
            if unknown:
                # The prior row is now durably marked unknown, including its link.
                try:draw_path(unknown).unlink(missing_ok=True)
                except OSError:pass
            try:
                reply,receipt=generate_media(c,ident,prompt,req['model'],[scene])
                if scene:
                    raw,boxes=drawing.frame_board(scene['output'],reply)
                    if reel.get('storyShots') and len(boxes)!=len(reel['storyShots']):
                        raise ValueError('取景框数量与文字镜头不符，请核对后再试')
                    receipt=dict(receipt,boxes=boxes,source=scene['id'])
                else:raw=drawing.paint(reply,reel['scale'])
            except Exception as exc:
                state='结果未知' if isinstance(exc,drawing.provider.Unconfirmed) or not isinstance(exc,ValueError) else '失败'
                reason=str(exc)[:150] if isinstance(exc,ValueError) else '结果未知，请先核对订阅记录'
                c.execute('insert into media_errors values(?,?)',(ident,reason))
                c.execute("update media set status=? where id=?",(state,ident))
                c.commit()
                raise ValueError('绘图未完成，已保留任务。'+reason) from exc
            receipt=dict(receipt,asset=ident,project=pid,episode=ep['id'],reel=reel['id'],revision=x['rev'],
                         kind=kind,png=hashlib.sha256(raw).hexdigest())
            c.execute("insert into drawing_receipts values(?,?)",(ident,json.dumps(receipt)))
            record_meter(c,pid,kind,receipt)
            c.execute("update media set status='完成',suffix='png',output=? where id=?",(raw,ident))
            c.commit()
            return dict(asset=ident)
    if a=='speechPlan':
        authorize_download(edit_required=True)
        if req['rev']!=x['rev']:raise RuntimeError('请刷新后重新准备台本')
        ep=next((e for e in json.loads(x['body'])['episodes'] if e['id']==req['ep']),None)
        if not ep:raise ValueError('请重新选择分集')
        parts=studio.speech_plan(ep,req['speech'],json.loads(x['body']).get('people',[]))
        return dict(ep=ep['id'],rev=x['rev'],parts=parts,voices=studio.system_voices())
    if a=='render':
        if not owner and not access["canexport"]:raise PermissionError("不允许导出")
        if req["rev"]!=x["rev"]:raise RuntimeError("请刷新项目后再合成")
        ep=next((e for e in json.loads(x['body'])['episodes'] if e['id']==req['ep']),None)
        if not ep:raise ValueError('请重新选择分集')
        doc=json.loads(x['body'])
        if doc.get('mode')=='Cinema':
            validate(doc)
            resolution=(doc.get('cinema') or {}).get('resolution','720p')
            ep=dict(ep,reels=[dict(r,resolution=resolution) for r in ep.get('reels',[])])
        speech=req.get('speech')
        if req.get('voice') and not speech:req=dict(req,reel='')
        if speech:
            if not req.get('voice') or req.get('reel') or req.get('animation') or 'board' in req:raise ValueError('音频不能关联卷或分镜')
            parts=studio.speech_plan(ep,speech,doc.get('people',[]))
            voices=req['voices']
            allowed=studio.system_voices()
            if not isinstance(voices,dict) or set(voices)!={r for r,t in parts} or any(v not in allowed for v in voices.values()):raise ValueError('请核对角色与可用音色')
            if speech=='director':
                texts=req['discussion']
                if not isinstance(texts,list) or len(texts)!=len(parts) or any(not isinstance(t,str) or not t.strip() for t in texts):raise ValueError('请逐条核对讨论台本')
                parts=[(pair[0],text.strip()) for pair,text in zip(parts,texts)]
            req=dict(req,parts=parts)
        board=None
        animation=req.get('animation') is True
        if animation:
            if not owner:raise PermissionError('仅所有者可使用 Gemini 动画')
            if 'board' not in req or req.get('model')!=media_terms()['model']:raise ValueError('请核对分镜与动画模型')
        if 'board' in req:
            if req.get('voice') or not req.get('reel') or 'expectedAnchor' not in req:
                raise ValueError('请选定单卷分镜和过渡')
            matches=[r for r in ep['reels'] if r['id']==req['reel']]
            if len(matches)!=1:raise ValueError('请重新核对卷')
            reel=matches[0]
            if reel.get('transition','自然过渡') not in ('自然过渡','尾帧续接'):
                raise ValueError('请核对过渡')
            if reel.get('transition')=='尾帧续接' and ep['reels'][0]['id']==reel['id']:
                raise ValueError('首卷请使用自然过渡')
            board=c.execute("""select m.id,m.output,r.receipt,a.previous from media m
                left join drawing_receipts r on r.asset=m.id left join media_anchor a on a.asset=m.id
                where m.pid=? and m.ep=? and m.reel=? and m.kind='分镜图' and m.status='完成'
                and m.chosen=1 and m.suffix='png'""",(pid,ep['id'],req['reel'])).fetchone()
            if not board or board['id']!=req['board']:raise RuntimeError('选用分镜已变，请重新核对')
            receipt=json.loads(board['receipt'] or '{}')
            scene_png=board['output']
            boxes=None
            if board['previous'] or receipt.get('source') or 'boxes' in receipt:
                parent=c.execute("""select output from media where pid=? and ep=? and reel=? and id=?
                    and status='完成' and kind='场景图' and suffix='png'""",
                    (pid,ep['id'],req['reel'],board['previous'])).fetchone()
                if not parent or receipt.get('source')!=board['previous'] or not receipt.get('boxes'):
                    raise ValueError('分镜来源或取景框缺失，请重新核对')
                scene_png=parent['output']
                boxes=receipt['boxes']
        anchor=None
        needs_anchor=False
        if req.get('reel') and not req.get('voice'):
            reels=ep['reels']
            index=next((i for i,r in enumerate(reels) if r['id']==req['reel']),None)
            if index and reels[index].get('transition')=='尾帧续接':
                needs_anchor=True
                anchor=c.execute("""select id,output from media where pid=? and ep=? and reel=?
                    and kind=? and status='完成' and suffix='mp4' and chosen=1""",
                    (pid,ep['id'],reels[index-1]['id'],'生成动画' if animation else '分镜预演' if board else '静帧样片')).fetchone()
        if 'expectedAnchor' in req and req['expectedAnchor']!=(anchor['id'] if anchor else None):
            raise RuntimeError('上一卷选用版本已变，未提交，请重新核对')
        if needs_anchor and not anchor:raise ValueError('请先在任务记录选用上一卷的已完成视频')
        if animation:
            locked=None
            if anchor and reel.get('continuity')=='固定机位沿用图层':
                if studio.panel_plan(reel)[2]!=[360]:
                    raise ValueError('固定机位续接请使用整幅分镜')
                saved=c.execute("select scale,shot,video from motion_layers where asset=?",(anchor['id'],)).fetchone()
                if not saved or saved['scale']!=reel.get('scale') or saved['video']!=hashlib.sha256(anchor['output']).hexdigest():
                    raise ValueError('上一卷缺少对应画幅的图层，请改用重新构图或选用新版动画。未发送。')
                locked=studio.animation_layers(saved['shot'],[360])[0]
                for layer in locked:
                    studio.end_coordinates(layer)
            import uuid
            ident=req.get('task')
            if not isinstance(ident,str) or str(uuid.UUID(ident))!=ident:raise ValueError('请刷新动画任务号')
            if c.execute('select 1 from media where id=?',(ident,)).fetchone():raise RuntimeError('该任务已提交')
            previous=c.execute("select id,status,stamp from media where pid=? and ep=? and reel=? and kind='生成动画' order by rowid desc limit 1",
                               (pid,ep['id'],reel['id'])).fetchone()
            active=c.execute("select id,stamp from media where pid=? and ep=? and reel=? and kind='生成动画' and status='处理中'",
                             (pid,ep['id'],reel['id'])).fetchall()
            for task in active:
                if not retry_ready(task['id'],task['stamp']):raise RuntimeError('动画仍在执行或无法核实状态')
                c.execute("update media set status='结果未知' where id=?",(task['id'],))
            if 'retryTarget' in req and (not previous or previous['id']!=req['retryTarget'] or previous['status'] not in ('失败','处理中','结果未知')):
                raise RuntimeError('原动画已有变化，请刷新任务记录')
            unknown=previous['id'] if previous and previous['status'] in ('处理中','结果未知') else None
            if req.get('retryOf')!=unknown:raise RuntimeError('动画任务已变，请重新核对')
            if unknown:c.execute('insert into draw_retry values(?,?)',(ident,unknown))
            kind='生成动画'
            with drawing_lock(ident):
                c.execute("insert into media values(?,?,?,?,?,?,?,'处理中',null,null,0)",(ident,pid,ep['id'],reel['id'],x['rev'],int(time.time()*1000),kind))
                c.execute('insert into video_board values(?,?)',(ident,board['id']))
                if anchor:c.execute('insert into media_anchor values(?,?)',(ident,anchor['id']))
                c.commit()
                try:
                    prompt,size,frames,first=studio.animation_input(reel,board['output'],anchor['output'] if anchor else None)
                    if locked:
                        prompt=studio.motion_prompt(prompt,locked)
                    reply,receipt=generate_media(c,ident,prompt,req['model'],[board,anchor])
                    if locked:
                        reply=studio.continue_motion(locked,reply)
                    suffix,raw=studio.animate(reply,size,frames,first)
                    final_shot=studio.animation_layers(reply,frames)[-1]
                    c.execute('insert into motion_layers values(?,?,?,?)',(ident,reel['scale'],json.dumps([final_shot]),hashlib.sha256(raw).hexdigest()))
                    receipt=dict(receipt,asset=ident,project=pid,episode=ep['id'],reel=reel['id'],revision=x['rev'],kind=kind,
                                 board=board['id'],anchor=anchor['id'] if anchor else None,frames=frames,video=hashlib.sha256(raw).hexdigest())
                    c.execute("insert into drawing_receipts values(?,?)",(ident,json.dumps(receipt)))
                    record_meter(c,pid,kind,receipt)
                    c.execute("update media set status='完成',suffix='mp4',output=? where id=?",(raw,ident))
                    c.commit()
                    return suffix,raw
                except Exception as exc:
                    c.rollback()
                    status='结果未知' if isinstance(exc,drawing.provider.Unconfirmed) or not isinstance(exc,ValueError) else '失败'
                    reason=str(exc)[:150] if isinstance(exc,ValueError) else '请检查动画任务记录，未自动重发'
                    c.execute("insert into media_errors values(?,?)",(ident,reason))
                    c.execute("update media set status=? where id=?",(status,ident))
                    c.commit()
                    raise ValueError('动画未完成。'+reason) from exc
        ident=key()
        kind="分角色围读" if speech=="cast" else "导演讨论" if speech=="director" else "分镜预演" if board else "本机朗读" if req.get("voice") else "静帧样片" if req.get("reel") else "多卷样片"
        from contextlib import nullcontext
        if speech:
            previous_job=c.execute("select id,stamp from media where pid=? and ep=? and rev=? and kind=? and status='处理中'",(pid,ep['id'],x['rev'],kind)).fetchone()
            if previous_job:
                if draw_state(previous_job['id'],previous_job['stamp'])!='interrupted':raise RuntimeError('本集同版本音频正在合成，请查任务记录')
                c.execute("update media set status='失败' where id=?",(previous_job['id'],))
                c.execute('insert or replace into media_errors values(?,?)',(previous_job['id'],'本机语音任务中断，已重新提交'))
        with drawing_lock(ident) if speech else nullcontext():
            c.execute("insert into media values(?,?,?,?,?,?,?,'处理中',null,null,0)",(ident,pid,ep["id"],req.get("reel",""),x["rev"],int(time.time()*1000),kind))
            if board:c.execute('insert into video_board values(?,?)',(ident,board['id']))
            if anchor:c.execute('insert into media_anchor values(?,?)',(ident,anchor['id']))
            c.commit()
            try:
                previous=anchor['output'] if anchor else None
                if board:suffix,raw=studio.motion(reel,scene_png,boxes,previous)
                else:suffix,raw=studio.build(ep,req,anchor=previous)
            except Exception as exc:
                c.execute('insert or replace into media_errors values(?,?)',(ident,str(exc)[:110] if isinstance(exc,ValueError) else '请检查本机合成环境与参考图片'))
                c.execute("update media set status='失败' where id=?",(ident,))
                c.commit()
                raise ValueError("合成失败，已保存任务记录。"+str(exc)[:110]) from exc
            c.execute("update media set status='完成',suffix=?,output=? where id=?",(suffix,raw,ident))
            c.commit()
            authorize_download(edit_required=True)
            return suffix,raw
    if a=='save':return change(c,pid,req['rev'],req['doc'],req.get("label","")[:100],byline())
    if a=='history':
        return [dict(r) for r in c.execute("""
            select h.rev,h.label,h.stamp,m.author,coalesce(m.description,'') description,
                   coalesce(m.revision,0) revision
            from history h left join history_meta m using(pid,rev)
            where h.pid=? order by h.rev desc""",(pid,))]
    if a in ('read','restore','label','deleteHistory'):
        version=req['version']
        if type(version) is not int or not 1<=version<2**63:
            raise ValueError('无效版本号')
        if a in ('label','deleteHistory'):
            deleting=a=='deleteHistory'
            if deleting and not owner:raise PermissionError("仅项目所有者可删除历史快照")
            current=c.execute("""select coalesce(m.revision,0),coalesce(m.description,''),h.label
                from history h left join history_meta m using(pid,rev)
                where h.pid=? and h.rev=?""",(pid,version)).fetchone()
            if not current:raise ValueError('该快照不存在')
            if not deleting and req['label']==current[2] and req.get('description',current[1])==current[1]:
                return {}
            expected=req.get('metadata',None if deleting else 0)
            if type(expected) is not int or expected!=current[0]:
                raise RuntimeError('版本名称或说明已变，请重新打开版本记录')
            if deleting:
                if type(req.get('rev')) is not int or req['rev']!=x['rev']:
                    raise RuntimeError('项目已变化，请重新核对要删除的版本')
                if version==x['rev']:raise ValueError('当前版本不能删除')
                removed=c.execute('delete from history where pid=? and rev=?',(pid,version))
                if removed.rowcount!=1:raise RuntimeError('版本未删除，请刷新核对')
                c.execute('delete from history_meta where pid=? and rev=?',(pid,version))
                return dict(deleted=version)
            label=req['label']
            description=req.get('description',current[1])
            if not isinstance(label,str) or not isinstance(description,str) or len(label)>100 or len(description)>600:
                raise ValueError('名称最多100字，说明最多600字')
            c.execute('update history set label=? where pid=? and rev=?',(label,pid,version))
            c.execute("""insert into history_meta values(?,?,null,?,1)
                on conflict(pid,rev) do update set description=excluded.description,revision=revision+1""",(pid,version,description))
            return {}
        value=c.execute('select body from history where pid=? and rev=?',(pid,version)).fetchone()
        if not value:
            raise ValueError('该快照不存在')
        doc=json.loads(value['body'])
        if a=='read':
            return doc
        return change(c,pid,req['rev'],doc,"恢复 v"+str(version),byline())
    if a=='inspect':
        ep=next((e for e in json.loads(x['body'])['episodes'] if e['id']==req['ep']),None)
        if not ep or req.get('rev',x['rev'])!=x['rev']:raise RuntimeError('分集或稿件已变，请刷新')
        checks=continuity.inspect(ep['text'])
        if req.get('compareLast') is True:
            return dict(original=checks,comparison=continuity.without_last_scene(ep,checks))
        return checks
    if a=='ask':
        if not owner and req.get('skill')!='S16':
            raise PermissionError("只有本机项目所有者可使用写作订阅")
        if x['rev']!=req['rev']:raise RuntimeError("版本已变，请刷新")
        if req.get('skill')!='S16' and req.get('model',None if assistant.codex_mode else assistant.writer.MODEL)!=assistant.writer.MODEL:
            raise RuntimeError('写作模型已变化，请刷新后核对')
        with writing_request(pid,req):
            if row(c,pid)['rev']!=x['rev']:raise RuntimeError('稿件已变，请重新核对')
            project=json.loads(x['body'])
            if 'novel' in req:
                if req.get('scope')!='selection' or req.get('skill')!='S12' or not req.get('selection'):
                    raise ValueError('请先选择小说段落')
                chapter=next((y for y in project.get('chapters',[]) if y['id']==req['novel']),None)
                if not chapter or req['selection'] not in chapter['body']:raise ValueError('章节或选区已变化')
                project={'episodes':[dict(id=req['ep'],title=chapter['title'],text=chapter['body'])]}
            result=assistant.ask(project,req)
            if not c.in_transaction:c.execute('begin immediate')
            if row(c,pid)['rev']!=x['rev']:raise RuntimeError('生成期间项目已经更新，回答未写入')
            if req.get('skill')!='S16':
                record_meter(c,pid,'写作',result.get('receipt') or {})
            c.execute("insert into usage values(?,?,?)",(pid,time.time(),'S16' if req.get('skill')=='S16' else ','.join(result['skills'])))
            c.commit()
            return dict(**result,rev=x['rev'])
    if not owner:raise PermissionError("仅所有者可管理成员")
    if a=='projectLink':return project_link(c,pid)
    if a=='directory':
        term=req.get('term','').strip().casefold()
        if not term:return []
        found=c.execute("select m.id,m.name,coalesce(lp.person_id,m.id) personId,json_extract(d.body,'$.title') projectTitle from members m left join local_people lp on lp.mid=m.id join docs d on d.id=m.pid join access_type a on a.mid=m.id where a.kind='person' and m.pid!=? order by m.name",(pid,))
        return [dict(m) for m in found if term in m['name'].casefold()][:20]
    if a in ('members','sharing','restrict'):
        if a=='restrict':
            c.execute('insert or replace into sharing values(?,?)',(pid,int(bool(req['restricted']))))
        current=c.execute('select restricted from sharing where pid=?',(pid,)).fetchone()
        rows=[dict(r) for r in c.execute("select m.id,m.name,m.role,m.canexport,coalesce(v.version,0) memberVersion,coalesce(a.kind,'link') kind,t.title,case when a.kind='person' then coalesce(lp.person_id,m.id) end personId from members m left join local_people lp on lp.mid=m.id left join member_versions v on v.mid=m.id left join access_type a on a.mid=m.id left join titles t on t.pid=m.pid and t.principal=m.id where m.pid=?",(pid,))]
        if a=='members':return rows
        stable=c.execute('select mid from project_links where pid=?',(pid,)).fetchone()
        result=dict(restricted=bool(current and current[0]),members=rows)
        if stable:result['projectLinkId']=stable[0]
        return result
    if a in ('invite','role'):
        if req['role'] not in ('view','edit'):raise ValueError('无效角色')
        if a=='invite':
            kind=req.get('kind','link')
            if kind not in ('link','person') or not req['name'].strip():raise ValueError('请填写名称和有效类别')
            if kind=='link' and c.execute('select 1 from sharing where pid=? and restricted=1',(pid,)).fetchone():
                raise ValueError('项目仅限指定成员')
            req['name']=req['name'].strip()
            if len(req['name'])>60:raise ValueError('名称不能超过60个字符')
            if type(req.get('export')) is not bool:raise ValueError('请明确导出权限')
            person_id=None
            if req.get('sourceMember'):
                src=c.execute("select m.name,coalesce(lp.person_id,m.id) personId from members m left join local_people lp on lp.mid=m.id join access_type a on a.mid=m.id where m.id=? and m.pid!=? and a.kind='person'",(req['sourceMember'],pid)).fetchone()
                if not src or src['name']!=req['name'] or kind!='person':
                    raise ValueError('成员已变化，请重新检索')
                person_id=src['personId']
                if c.execute("select 1 from members m left join local_people lp on lp.mid=m.id where m.pid=? and coalesce(lp.person_id,m.id)=?",(pid,person_id)).fetchone():
                    raise ValueError('此本机成员已在项目中')
            if kind=='person' and c.execute("select 1 from members m join access_type a on a.mid=m.id where m.pid=? and a.kind='person' and trim(m.name)=?",(pid,req['name'])).fetchone():
                raise ValueError('当前项目已有同名指定成员，请核对身份或加上区分信息')
            code,mid=key(),key()
            c.execute('insert into members values(?,?,?,?,?,?)',(mid,pid,req['name'][:60],req['role'],sha(code),int(req['export'])))
            c.execute('insert into access_type values(?,?)',(mid,kind))
            if person_id:
                c.execute('insert into local_people values(?,?)',(mid,person_id))
            return dict(code=code)
        version=req.get('memberVersion')
        if type(version) is not int or not 0<=version<2**63-1:
            raise RuntimeError('权限版本已变，请重新读取')
        if type(req.get('export')) is not bool:raise ValueError('无效导出设置')
        updated=c.execute('''update members set role=?,canexport=? where pid=? and id=?
            and coalesce((select version from member_versions where mid=members.id),0)=?''',
            (req['role'],int(req['export']),pid,req['member'],version))
        if updated.rowcount!=1:raise RuntimeError('成员权限已变或访问已撤回，请重新读取')
        return {}
    if a=='revoke':
        mid=req['member']
        if c.execute('delete from members where pid=? and id=?',(pid,mid)).rowcount!=1:raise ValueError('找不到成员')
        c.execute('delete from access_type where mid=?',(mid,))
        c.execute('delete from titles where pid=? and principal=?',(pid,mid))
        c.execute('delete from profiles where principal=?',(mid,))
        return {}
    raise ValueError("无此操作")

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,data,kind='application/json',code=200,suffix=None):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; img-src 'self' data: blob:; media-src 'self' blob: data:; style-src 'self' 'unsafe-inline'")
        if suffix:self.send_header('Content-Disposition','attachment; filename="Laper.'+suffix+'"')
        self.end_headers()
        self.wfile.write(data)
    def allowed(self):
        addr="127.0.0.1:"+str(self.server.server_port)
        return self.headers.get("Host")==addr and self.headers.get("Origin","http://"+addr)=="http://"+addr
    def do_GET(self):
        if not self.allowed():return self.respond({},code=404)
        if self.path=='/paper.png':return self.respond(formats.paper_tile(),'image/png')
        if self.path not in files:return self.respond({},code=404)
        name,mime=files[self.path]
        body=(HERE/name).read_bytes()
        self.respond(body,mime)
    def session_request(self,c,payload,token):
        now=time.monotonic()
        action=payload.get('action')
        ticket=sha(token)
        if token.startswith('window.'):
            with self.server.session_lock:
                if action=='logout':
                    closed=self.server.windows.pop(ticket,None)
                    if closed and closed[0]:
                        c.execute('delete from browser_sessions where digest=?',(closed[1],))
                    return dict(closed=True)
                row=self.server.windows.get(ticket)
                if not row or now-row[2]>86400:
                    self.server.windows.pop(ticket,None)
                    raise PermissionError("窗口会话已结束，请从启动器重新进入")
                owner,digest,_=row
                self.server.windows[ticket]=(owner,digest,now)
            return dispatch(c,payload,owner,None,access_digest=digest)
        remember = token.startswith('launch.')
        if token.startswith('browser.'):
            if action!='list' or payload.get('windowSession') is not True:
                raise PermissionError('请重新打开工作台')
            if not c.execute('select 1 from browser_sessions where digest=? and expires>?',(ticket,time.time())).fetchone():
                raise PermissionError('浏览器登录已过期，请重新启动工作台')
            token=self.server.owner
        if remember:
            with self.server.session_lock:
                if (action!='list' or payload.get('windowSession') is not True
                        or now>=self.server.launch_until
                        or not secrets.compare_digest(ticket,self.server.launch_digest)):
                    raise PermissionError('启动链接已使用或过期，请重新打开 Laper')
                self.server.launch_until=0
                self.server.launch_digest=''
            token=self.server.owner
            browser='browser.'+key()
            ticket=sha(browser)
            c.execute('delete from browser_sessions where expires<=?',(time.time(),))
            c.execute('insert into browser_sessions values(?,?)',(ticket,int(time.time())+30*86400))
        owner=secrets.compare_digest(token,self.server.owner)
        result=dispatch(c,payload,owner,token)
        if action=='list' and payload.get('windowSession') is True:
            access='window.'+key()
            with self.server.session_lock:
                sessions=self.server.windows
                for ident in [k for k,v in sessions.items() if now-v[2]>86400]:
                    del sessions[ident]
                if len(sessions)>=4096:raise RuntimeError("活动窗口过多，请先退出闲置窗口")
                sessions[sha(access)]=(owner,ticket,now)
            result.update(windowAccess=access)
            if remember:result.update(browserAccess=browser)
        return result
    def do_POST(self):
        if not self.allowed() or self.path!="/api":return self.respond({},code=403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if n<1 or n>16000000:raise ValueError("请求过大或为空")
            token=self.headers.get('Authorization','').removeprefix('Bearer ')
            payload=json.loads(self.rfile.read(n))
            with closing(db()) as c, c:
                if payload.get('action') in ['saveSuggestion','keepReader','readerNote','readerLike','removeReaderNote','removeReader','save','draw','render','restore','deleteHistory','role','revoke','label','invite','projectLink','choose','restrict','deleteProfile','profile','setProfile','setTitle']:c.execute('begin immediate')
                result=self.session_request(c,payload,token)
            if isinstance(result,tuple):self.respond(result[1],'application/octet-stream',suffix=result[0])
            else:self.respond(result)
        except PermissionError as e:self.respond(dict(error=str(e)),code=403)
        except RuntimeError as e:self.respond(dict(error=str(e)),code=409)
        except (KeyError,TypeError,AttributeError,ValueError,IndexError) as e:self.respond(dict(error=str(e)[:190]),code=400)
        except OSError:self.respond(dict(error="请核对本机存储和服务状态。"),code=503)
        except Exception as e:self.respond(dict(error="未完成 · "+type(e).__name__),code=500)

def serve(port):
    setup()
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.windows={}
    server.session_lock=threading.Lock()
    server.owner=key()
    server.launch_until=0
    server.launch_digest=''
    return server
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=17842)
    parser.add_argument('--direct',action='store_true')
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    try:
        server=serve(args.port)
    except OSError as exc:
        import errno
        if exc.errno!=errno.EADDRINUSE:raise
        raise SystemExit('端口已占用。请检查已启动的服务，或选择其他端口。')
    if not (args.open or args.direct):
        print(f'http://127.0.0.1:{server.server_port}/#access={server.owner}',flush=True)
    else:
        print(f"工作台 http://127.0.0.1:{server.server_port}/",flush=True)
        launch='launch.'+key()
        server.launch_digest=sha(launch)
        server.launch_until=time.monotonic()+180
        url=f'http://127.0.0.1:{server.server_port}/#access={launch}'
        if args.open:
            from launcher import open_chrome
            opened=open_chrome(url)
        else:
            opened=False
        if not opened:
            print('请在自己的浏览器打开下方一次性链接，三分钟内有效，请勿分享。',flush=True)
            print(url,flush=True)
        del launch,url
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
