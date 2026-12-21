"""Independent, in-memory script interchange. Never load external XML references."""
import io
from collections import Counter
from hashlib import sha256
import re
import zipfile
import xml.etree.ElementTree as ET

TYPES=['Action','Scene Heading','Character','Parenthetical','Dialogue','Transition','Annotation','Subtitle']
FORMATS=['PDF','DOCX','TXT','FDX','Fountain']
ITEMS=['剧本','大纲','节拍','分场','分镜','选角','勘景','道具']
def lines(ep):
    return [(ep.get("types",{}).get(str(i),'Action'),v) for i,v in enumerate(re.split(r'\r\n|\r|\n',ep["text"]))]

def import_fdx(text):
    if re.search(r'<!',text):raise ValueError("请使用无外部声明的 FDX")
    try: doc=ET.fromstring(text)
    except ET.ParseError:raise ValueError("FDX 结构不完整")
    if doc.tag!="FinalDraft" or doc.get("DocumentType","Script")!="Script":raise ValueError("仅支持剧本 FDX")
    rows=doc.findall("./Content/Paragraph")
    if not rows: raise ValueError("没有可用段落")
    paragraphs=[]
    spans={}
    types={}
    for row in rows:
        # The editor assigns types per logical line, including empty lines.
        chunks=[]
        runs=[]
        def finish_line():
            key=str(len(paragraphs))
            types[key]=row.get('Type','Action')
            paragraphs.append(''.join(chunks))
            if any(style for _,style in runs):spans[key]=runs.copy()
            chunks.clear()
            runs.clear()
        previous_cr=False
        for node in row.iter('Text'):
            style=node.get('Style','')
            value=node.text or ''
            if not value:continue
            if previous_cr and value.startswith('\n'):value=value[1:]
            previous_cr=value.endswith('\r')
            for n,part in enumerate(re.split(r'\r\n|\r|\n',value)):
                if n:finish_line()
                if part:
                    chunks.append(part)
                    runs.append([len(part),style if valid_style(style) else ''])
        finish_line()
    ep=dict(text="\n".join(paragraphs),types=types)
    if spans:
        ids=[paragraph_id(row) for row in lines(ep)]
        counts=Counter(ids)
        ep['fdxRuns']={'source':sha256(ep['text'].encode()).hexdigest(),
                       'rows':{k:[ids[int(k)],counts[ids[int(k)]],runs] for k,runs in spans.items()}}
    return ep

def valid_style(style):
    return (isinstance(style,str) and 0<len(style)<=64 and
            all(x in ('Bold','Italic','Underline','Strikeout') for x in style.split('+')))

def paragraph_id(row):
    return sha256(('\0'.join(row)).encode()).hexdigest()

def retained_runs(ep,rows):
    # Never store or reinsert deleted script text. Ambiguous edits lose styling.
    meta=ep.get('fdxRuns')
    if not isinstance(meta,dict) or not isinstance(meta.get('rows'),dict):return {}
    intact=meta.get('source')==sha256(ep['text'].encode()).hexdigest()
    ids=[paragraph_id(row) for row in rows]
    counts=Counter(ids)
    # Locate unique unchanged paragraphs by type and text even after reordering.
    moved={}
    if not intact:
        for candidate in meta['rows'].values():
            if not isinstance(candidate,list) or len(candidate)!=3:continue
            key,count,_=candidate
            if isinstance(key,str) and count==1 and counts[key]==1:
                moved[key]=candidate if key not in moved else None
    result={}
    for i,(_,text) in enumerate(rows):
        entry=meta['rows'].get(str(i)) if intact else moved.get(ids[i])
        if not isinstance(entry,list) or len(entry)!=3:continue
        key,count,runs=entry
        if key!=ids[i] or not (intact or count==counts[key]==1):continue
        if not isinstance(runs,list) or not runs or len(runs)>len(text):continue
        if not all(isinstance(r,list) and len(r)==2 and type(r[0]) is int and r[0]>0
                   and (r[1]=='' or valid_style(r[1])) for r in runs):continue
        if sum(r[0] for r in runs)==len(text):result[i]=runs
    return result

COLUMNS={"节拍":{"name":"情节点","body":"转折与因果","scene":"场号"},"分镜":{"scene":"场号","no":"镜号","name":"画面与动作","size":"景别","lens":"焦距 mm","angle":"角度","move":"运镜","duration":"秒","body":"不能提前揭示的信息"},"选角":{"name":"姓名","alias":"别名","age":"年龄","job":"职业","body":"动机与经历","source":"原文出处","casting":"选角与表演"},"勘景":{"name":"地点","group":"分组","parent":"空间联系","body":"勘景资料","source":"出处"},"道具":{"name":"物件 / 服装","category":"分类","themeColor":"主题色","imageNote":"图片备注","state":"当前状态","scene":"出现位置","body":"连续性与变化"}}

# Same heading grammar as core.js. Keep saved annotations separate from live references.
_LOCATION_HEAD=re.compile(r'^(?:第?(\d+)[-.场、 ]+)?(内外景|内景|外景|[内外](?=[ .·])|(?:INT\.?\s*\/\s*EXT|EXT\.?\s*\/\s*INT)\.?(?=\s)|(?:INT|EXT)(?:\.(?![a-z0-9])|(?=\s)))\s*[-.·：:]?\s*(.+)$',re.I)
_LOCATION_TIME=re.compile(r'[\s·\-—]+(日|夜|晨|黄昏|凌晨|傍晚|白天|午|连续|稍后|片刻后|同时|(?:DAY|NIGHT)\s*[-—]\s*CONTINUOUS|(?:EARLY|LATE|NEXT|SAME|LATER THAT) (?:DAY|NIGHT|MORNING|AFTERNOON|EVENING)|SAME TIME|DAY|NIGHT|NOON|DAWN|DUSK|CONTINUOUS|MOMENTS LATER|LATER|SAME)$',re.I)
_LOCATION_MOD=re.compile(r'(?:\s*[-—]\s*(?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前)|\s*(?:\((?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前)\)|（(?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前)）)|\s+(?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前))$',re.I)

def heading_place(line,existing=()):
    line=line.strip()
    line=re.sub(r'^【\d+-(\d+)\s+((?:内外景|内景|外景)·.+)】$',r'\1 \2',line)
    head=_LOCATION_HEAD.match(line)
    rest=head[3] if head else line
    timed=re.fullmatch(r'(.+)·(?:(?:(?:(?:[零一二三四五六七八九十百两数多0-9]+个?(?:日|天|周|月|年)(?:后|前)|次日|翌日|当天)(?:上午|早晨|下午|晚上|晚|夜|晨|日|傍晚|凌晨|中午|黄昏|\d{1,2}:\d{2}))|当晚)|(?:\d{4}年)?\d{1,2}月\d{1,2}日(?:上午|早晨|下午|晚上|晚|\d{1,2}:\d{2}))',rest)
    if timed:return timed[1]
    span=re.search(r'\s*[-—·]\s*(?:DAY|NIGHT)\s+(?:TO\s+(?:DAY|NIGHT)|/\s*LATER)$',rest,re.I)
    if span and span.start()>0:
        legacy=_LOCATION_TIME.sub('',rest).strip()
        return legacy if legacy in existing else rest[:span.start()].strip()
    tagged=re.search(r"(?:\s*-\s*|\s+)(?:\[[^\[\]\r\n]{1,64}\]|\([0-9]{4}\)|/\s*DRIVING)$",rest,re.I)
    if tagged:
        prefix=rest[:tagged.start()]
        suffix=_LOCATION_TIME.search(prefix)
        if suffix and suffix.start()>0 and re.search('[-—·]',suffix[0]):
            return rest if rest in existing else prefix[:suffix.start()].strip()
    body=_LOCATION_MOD.sub('',rest)
    when=_LOCATION_TIME.search(body)
    if not when or (rest[:when.start()].upper() in ('A','THE','AN') and not re.search('[-—·]',when[0])):
        return re.sub('[-—]$', '', rest).strip()
    return body[:when.start()].strip()

def location_sources(project,episodes):
    from collections import Counter,defaultdict
    places=project.get('places') or []
    if not places:return []
    counts=Counter(r.get('name') for r in places)
    refs=defaultdict(list)
    selected={ep['id'] for ep in episodes}
    for i,ep in enumerate(project['episodes'],1):
        if ep['id'] not in selected:continue
        for j,(kind,line) in enumerate(lines(ep),1):
            if kind!='Scene Heading':continue
            key=heading_place(line,counts)
            if key:refs[key].append(f"{i} · {ep.get('title','')} L{j}")
    for row in places:
        key=row.get('name')
        label=('当前无匹配场头' if not refs[key] else '同名地点，待核对' if counts[key]>1
               else '当前场头　'+' / '.join(refs[key]))
        yield dict(row,source=label+(' | 原始出处　'+row['source'] if row.get('source') else ''))

def content(p,e,item,columns=None,scene=None,selected=None):
    if item=="剧本":return lines(e)
    if item=="大纲":return [('Action',x) for x in e['outline'].splitlines()]
    if item=="分场":return [(t,x) for t,x in lines(e) if t=='Scene Heading']
    key=dict(节拍='beats',分镜='shots',选角='people',勘景='places',道具='props')[item]
    rows=(p if item in ('选角','勘景','道具') else e).get(key,[])
    if item=='分镜' and any(row.get('orphan') for row in rows):
        raise ValueError('尚有待关联的镜头，请先在分镜页指定场次')
    if item=='分镜' and scene is not None:
        rows=[row for row in rows if str(row.get('scene'))==scene]
        if not rows:raise ValueError('所选场次没有可导出的镜头')
    if item=='勘景':rows=location_sources(p,selected or p['episodes'])
    allowed=COLUMNS[item]
    keys=[k for k in allowed if columns is None or k in columns]
    out=[]
    for row in rows:
        values=[]
        order=keys if columns is not None else [k for k in row if k in allowed]
        for k in order:
            value='待关联' if item=='节拍' and k=='scene' and row.get('orphan') else row.get(k)
            if type(value) not in (str,int,float) or value=='':continue
            values.append(str(value) if columns is None or k=='name' else allowed[k]+' '+str(value))
        if values:out.append(('Action',' | '.join(values)))
    return out

def fountain(rows):
    blocks=[]
    speaking=False
    for kind,text in rows:
        if kind=='Character':
            blocks.append('@'+text)
            speaking=True
        elif kind in ('Dialogue','Parenthetical'):
            match=re.fullmatch(r'([一-鿿·]{1,5}|[a-zA-Z][a-zA-Z .\-]{0,25})(?:[（(]([^（）()]*(?:[）)][（(][^（）()]*)*)[）)])?[：:](.+)',text) if kind=='Dialogue' else None
            if match:
                name,aside,line=match.groups()
                if aside:aside=re.sub('[）)][（(]','，',aside)
                blocks.append('@'+name+('\n('+aside+')' if aside else '')+'\n'+line)
                speaking=True
            elif speaking:
                blocks[-1]+='\n'+('('+(text[1:-1] if (text[:1],text[-1:]) in [('(',')'),('（','）')] else text)+')' if kind=='Parenthetical' else text)
            else:
                blocks.append(text)
        else:
            blocks.append({'Scene Heading':'.','Transition':'>','Action':'!'}.get(kind,'')+text if text else '')
            speaking=False
    return '\n\n'.join(blocks).encode('utf-8')

def check_xml(rows):
    for i,(_,line) in enumerate(rows,1):
        bad=re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]',line)
        if bad:
            raise ValueError(f'导出第 {i} 段含不支持的字符 U+{ord(bad[0]):04X}，请移除该字符或使用 TXT 保留原稿')

def fdx(rows,styles=None):
    check_xml(rows)
    root=ET.Element('FinalDraft',DocumentType='Script',Template='No',Version='1')
    body=ET.SubElement(root,'Content')
    for i,(t,x) in enumerate(rows):
        paragraph=ET.SubElement(body,'Paragraph',Type=t)
        offset=0
        for length,style in (styles or {}).get(i,[(len(x),'')]):
            node=ET.SubElement(paragraph,'Text')
            if style:node.set('Style',style)
            node.text=x[offset:offset+length]
            offset+=length
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)

def paper_size(opt):
    return (612,792) if opt.get('style')=='Hollywood' else (595,842)

def margins(kind,opt):
    if opt.get('style')=='Hollywood':
        return {'Character':207,'Parenthetical':175,'Dialogue':140}.get(kind,68),135 if kind=='Dialogue' else 68
    return 68,68

def docx(rows,opt=None):
    check_xml(rows)
    opt=opt or {}
    width,height=paper_size(opt)
    buf=io.BytesIO()
    root=ET.Element("w:document",{"xmlns:w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"})
    body=ET.SubElement(root,'w:body')
    for t,x in rows:
        p=ET.SubElement(body,"w:p")
        if t in ('Character','Dialogue','Parenthetical','Transition'):
            props=ET.SubElement(p,'w:pPr')
            left,right=margins(t,opt)
            ET.SubElement(props,'w:ind',{'w:left':str((left-68)*20),'w:right':str((right-68)*20)})
            ET.SubElement(props,'w:jc',{'w:val':'right' if t=='Transition' else 'left'})
        run=ET.SubElement(p,"w:r")
        if t=='Episode':
            props=ET.Element('w:pPr')
            p.insert(0,props)
            ET.SubElement(props,'w:keepNext')
            rpr=ET.SubElement(run,'w:rPr')
            ET.SubElement(rpr,'w:b')
            ET.SubElement(rpr,'w:sz',{'w:val':'32'})
        if t=='Scene Heading':ET.SubElement(ET.SubElement(run,"w:rPr"),"w:b")
        ET.SubElement(run,"w:t",{"xml:space":"preserve"}).text=x
    section=ET.SubElement(body,'w:sectPr')
    ET.SubElement(section,'w:pgSz',{'w:w':str(width*20),'w:h':str(height*20)})
    ET.SubElement(section,'w:pgMar',{'w:'+k:str(v*20) for k,v in
        dict(top=68,right=68,bottom=55,left=68,header=38,footer=30,gutter=0).items()})
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml',ET.tostring(root,encoding='utf-8',xml_declaration=True))
    return buf.getvalue()

from functools import lru_cache
from threading import Lock
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics

_font_lock=Lock()
def needs_fallback(text):
    return re.search(r'[\u0080-\u036f\U00010000-\U0010ffff]',text) is not None

@lru_cache(maxsize=128)
def pictogram(char):
    from PIL import Image,ImageDraw,ImageFont
    from reportlab.lib.utils import ImageReader
    try:
        face=ImageFont.truetype('/System/Library/Fonts/Apple Color Emoji.ttc',160)
        tile=Image.new('RGBA',(160,160))
        ImageDraw.Draw(tile).text((0,0),char,font=face,embedded_color=True)
        if tile.getbbox():return ImageReader(tile)
    except OSError:pass
    raise ValueError(f'本机字体无法显示 U+{ord(char):04X}，请使用 Word 或 TXT 保留原文')

class ScriptFont(TTFont):
 def addObjects(self,doc):
  names=[self.getSubsetInternalName(i,doc)[1:] for i in range(len(self.state[doc].subsets))]
  super().addObjects(doc)
  for name in names:
   stream=doc.idToObject[doc.idToObject[name].ToUnicode.name]
   stream.content=re.sub(r'<([0-9a-fA-F]{5,6})>',lambda m:'<'+chr(int(m[1],16)).encode('utf-16-be').hex() +'>',stream.content)

def row_font(text):
    if not needs_fallback(text):return 'STSong-Light'
    name='LaperScript'
    with _font_lock:
        if name not in pdfmetrics.getRegisteredFontNames():
            try:
                font=ScriptFont(name,'/System/Library/Fonts/STHeiti Light.ttc')
            except Exception as e:
                raise ValueError('多语言 PDF 需要本机华文黑体，请改用 Word 或 TXT') from e
            # The blank glyph reserves an em for each colour symbol. ToUnicode keeps its actual code point.
            font.icons=set()
            for n in range(0x1f000,0x1fb00):
                if n not in font.face.charToGlyph:
                    font.face.charToGlyph[n]=font.face.charToGlyph[0x3000]
                    font.face.charWidths[n]=1000
                    font.icons.add(n)
            pdfmetrics.registerFont(font)
    return name

def draw_part(c,font,left,y,text,size,right=False):
    c.setFont(font,size)
    if right:left-=pdfmetrics.stringWidth(text,font,size)
    if font=='LaperScript':
        face=pdfmetrics.getFont(font)
        x=left
        for char in text:
            if ord(char) in face.icons:
                c.drawImage(pictogram(char),x,y-size*.14,size,size,mask='auto')
            elif ord(char) not in face.face.charToGlyph and not char.isspace():
                raise ValueError(f'本机字体无法显示 U+{ord(char):04X}，请使用 Word 或 TXT 保留原文')
            x+=pdfmetrics.stringWidth(char,font,size)
    c.drawString(left,y,text)

def clusters(text):
    import unicodedata
    start=0
    for i in range(1,len(text)):
        c=text[i]
        if (text[i-1]=='\u200d' or c=='\u200d' or unicodedata.category(c).startswith('M')
            or '\U0001f3fb'<=c<='\U0001f3ff'
            or (i-start==1 and all('\U0001f1e6'<=ch<='\U0001f1ff' for ch in (text[start],c)))):
            continue
        yield start,text[start:i]
        start=i
    if text:yield start,text[start:]

def layout(rows,opt):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    font='STSong-Light'
    if font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(font))
    w,h=paper_size(opt)
    y=h-68
    number=0
    page=1
    parts=[]
    for line,(t,x) in enumerate(rows):
        if t=='Episode' and y<130:
            page+=1
            y=h-68
        if t=='Scene Heading':
            number+=1
            y-=10
            if opt.get("numbers"):x=f"{opt.get('prefix','')}{number:02}  {x}"
        left,right=margins(t,opt)
        limit=w-left-right
        size=17 if t=='Episode' else 13 if t=='Scene Heading' else 11
        font=row_font(x)
        width=offset=0
        chunks=[]
        start=0
        for i,unit in clusters(x):
            d=pdfmetrics.stringWidth(unit,font,size)
            if i>start and width+d>limit:
                chunks.append(x[start:i])
                start=i
                width=0
            width+=d
        chunks.append(x[start:])
        for part in chunks:
            if y<55:
                page+=1
                y=h-68
            parts.append([page,line,offset,y,left,size,t=='Transition',part])
            offset+=len(part.encode('utf-16-le'))//2
            y-=19
    return dict(width=w,height=h,pages=page,parts=parts)

def paper_tile():
    """One deterministic tile shared by the light editor and PDF paper."""
    from PIL import Image
    import random
    rng=random.Random(188)
    grain=Image.frombytes('L',(128,128),rng.randbytes(128*128))
    channels=[grain.point([base+round((i-128)/24) for i in range(256)]) for base in (250,247,236)]
    out=io.BytesIO()
    Image.merge('RGB',channels).save(out,format='PNG')
    return out.getvalue()

def pdf(rows,opt):
    from reportlab.pdfgen.canvas import Canvas
    plan=layout(rows,opt)
    w,h=plan['width'],plan['height']
    font='STSong-Light'
    buf=io.BytesIO()
    c=Canvas(buf,pagesize=(w,h))
    if opt.get('paper'):
        from reportlab.lib.utils import ImageReader
        from math import ceil
        tile=ImageReader(io.BytesIO(paper_tile()))
        c.beginForm('LetterPaper',0,0,w,h)
        # Preserve paper color when a viewer suppresses images or rounds tile edges.
        c.setFillColorRGB(.99,.976,.93)
        c.rect(0,0,w,h,fill=1,stroke=0)
        for x in range(0,ceil(w),96):
            for y in range(0,ceil(h),96):
                c.drawImage(tile,x,y,96,96)
        c.endForm()
    def start():
        if opt.get('paper'):
            c.doForm('LetterPaper')
        if opt.get('watermark'):
            c.saveState();c.translate(w/2,h/2);c.rotate(38)
            mark=opt['watermark'][:30]
            from reportlab.pdfbase import pdfmetrics
            face=row_font(mark)
            scale=min(42,(w-100)/max(1,pdfmetrics.stringWidth(mark,face,1)))
            c.setFillColorRGB(.87,.87,.87)
            draw_part(c,face,-pdfmetrics.stringWidth(mark,face,scale)/2,0,mark,scale)
            c.restoreState()
        c.setFillColorRGB(.09,.10,.13)
        c.setFont(font,11)
        if opt.get("pages"):c.drawRightString(w-60,h-38,str(c.getPageNumber()))
    start()
    fonts=[row_font((str(opt.get('prefix','')) if t=='Scene Heading' and opt.get('numbers') else '')+x) for t,x in rows]
    for page,line,offset,y,left,size,right,part in plan['parts']:
        if c.getPageNumber()!=page:
            c.showPage()
            start()
        draw_part(c,fonts[line],w-68 if right else left,y,part,size,right)
        c.setFillColorRGB(.09,.10,.13)
    c.save()
    return buf.getvalue()

def export(p,opt):
    if not isinstance(opt.get('ep'),str):
        raise ValueError('请重新选择有效的分集')
    if 'style' in opt and opt['style'] not in ('Asian','Hollywood'):
        raise ValueError('请选择 Asian 或 Hollywood 版式')
    selected=opt.get('episodes',[opt['ep']])
    fmt=opt['format']
    items=opt['items']
    index={e['id']:e for e in p['episodes']}
    if (not isinstance(selected,list) or not selected or len(selected)>len(index)
        or any(not isinstance(k,str) or k not in index for k in selected)
        or len(set(selected))!=len(selected) or opt['ep'] not in index):
        raise ValueError("请重新选择有效的分集，每集只能选择一次")
    episodes=[index[k] for k in selected]
    if (not isinstance(items,list) or not items or fmt not in FORMATS or
        not set(items)<=set(ITEMS) or len(items)!=len(set(items))):
        raise ValueError("请检查格式和内容")
    if fmt in ('FDX','Fountain') and items!=['剧本']:raise ValueError("交换格式仅用于剧本")
    if fmt=='FDX' and opt.get('style','Hollywood')!='Hollywood':raise ValueError('FDX 要求 Hollywood 版式')
    if fmt=='Fountain' and len(episodes)>1:raise ValueError('额外格式 Fountain 仅支持单集')
    fields=opt.get('columns',{})
    if not isinstance(fields,dict):raise ValueError('请核对导出字段')
    for kind,keys in fields.items():
        if (kind not in items or kind not in COLUMNS or not isinstance(keys,list) or not keys or
            any(not isinstance(k,str) or k not in COLUMNS[kind] for k in keys) or len(set(keys))!=len(keys)):
            raise ValueError('请核对导出字段，每类资料至少选择一项')
    scene=opt.get('shotScene')
    if scene is not None and (not isinstance(scene,str) or not re.fullmatch('[1-9][0-9]*',scene)):
        raise ValueError('场次必须是正整数')
    if scene is not None and ('分镜' not in items or len(episodes)!=1 or selected[0]!=opt['ep']):
        raise ValueError('指定镜头场次时请只选择当前集')
    positions={ep['id']:i for i,ep in enumerate(p['episodes'],1)}
    def rows_for(ep,item):
        rows=content(p,ep,item,fields.get(item),scene,episodes)
        if opt.get('episodeNumbers') and fmt=='PDF' and item in ('剧本','分场'):
            numbered=[]
            n=0
            for t,x in rows:
                if t=='Scene Heading':
                    n+=1
                    x=f"{opt.get('prefix','')}{positions[ep['id']]:02}-{n:02}  {x}"
                numbered.append((t,x))
            return numbered
        return rows
    def render(item):
        styles={}
        if len(episodes)==1 or item in ('选角','勘景','道具'):
            rows=rows_for(episodes[0],item)
            if fmt=='FDX':styles=retained_runs(episodes[0],rows)
        else:
            rows=[]
            for episode in episodes:
                if rows:rows.append(('Action',''))
                if fmt in ('PDF','DOCX'):
                    position=positions[episode['id']]
                    title=episode['title']
                    if not re.match(rf'^第\s*{position}\s*集(?:\s|$|[：:·—-])',title):
                        title=f"第 {position} 集   {title}"
                    rows.append(('Episode',title))
                else:rows.append(('Action',episode['title']))
                part=rows_for(episode,item)
                if fmt=='FDX':
                    base=len(rows)
                    styles.update({base+i:v for i,v in retained_runs(episode,part).items()})
                rows.extend(part)
        if fmt=='FDX':return fdx(rows,styles)
        if fmt=='Fountain':
            return fountain(rows)
        if fmt=='TXT':
            if item!='剧本':return '\n'.join(x for _,x in rows).encode()
            if len(episodes)==1:return episodes[0]['text'].encode()
            return '\n\n'.join(ep['title']+'\n'+ep['text'] for ep in episodes).encode()
        if item=='剧本' and p.get('cover') and opt.get('includeCover',True) is True:rows=[('Character',p['title']),('Action',p['cover']),('Action','')]+rows
        return docx(rows,opt) if fmt=='DOCX' else pdf(rows,dict(opt,numbers=False) if opt.get('episodeNumbers') else opt)
    if len(items)==1:return fmt.lower(),render(items[0])
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for i in items:z.writestr(i+'.'+fmt.lower(),render(i))
    return 'zip',buf.getvalue()

def reference_text(filename,data):
    import base64
    if not isinstance(data,str) or len(data)>3300000:
        raise ValueError('临时附件超过 2.4 MB')
    raw=base64.b64decode(data,validate=True)
    ext=filename.lower().rsplit('.',1)[-1]
    if ext=='docx':
        with zipfile.ZipFile(io.BytesIO(raw)) as doc:
            item=doc.getinfo('word/document.xml')
            if item.file_size>6000000:
                raise ValueError('文档过大，请先摘录')
            xml=doc.read(item)
            if b'<!' in xml:raise ValueError('不支持此文档声明')
            tree=ET.fromstring(xml)
            ns='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
            text='\n'.join(''.join(x.text or '' for x in p.iter(ns+'t')) for p in tree.iter(ns+'p'))
    elif ext=='pdf':
        import fitz
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            if pdf.needs_pass or len(pdf)>150:
                raise ValueError('PDF 已加密或过长')
            text='\n'.join(p.get_text() for p in pdf)
    elif ext in ('txt','md','markdown'):
        text=raw.decode('utf-8-sig')
    else:
        raise ValueError('请使用 TXT、Markdown、PDF 或 DOCX')
    if not text.strip():raise ValueError('未读出文字，请先提取可复制正文')
    if len(text)>3800:raise ValueError('参考材料超过 3800 字，请先摘录，未截断发送')
    return text
