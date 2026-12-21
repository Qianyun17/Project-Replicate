"""Narrow text-grounded checks. Only quote the current version. Never mutate."""
import re

loss=re.compile(r'烧(?:掉|成灰|毁|尽)|熔(?:化|成)|撕(?:碎|成了?(?:碎片|两半))|销毁|(?:彻底)?砸碎|砸成(?:粉末|碎片)')
repair=re.compile(r'重新(?:铸|做|拼)|修复|替代品|替身|道具副本|复制品|梦境|幻觉|另一(?:张|把|个|只|枚|件|支)')
recall=re.compile(r'回放|闪回|录像显示|监控.{0,8}显示|倒叙')
def after_recall(line):
    return re.split(r'(?:回放|闪回)结束|(?:关掉|关闭|停止)(?:监控)?回放后',line)[-1]

def has_recall(line):
    line=after_recall(line)
    return any(not re.search(r'(?:不是|并非|没有|未出现|不属于|并无|非)(?:一段|任何|监控|录像|视频|的| )*$',line[:m.start()]) for m in recall.finditer(line))

witness=re.compile(r'看清|看见|听清|听见|得知|读到|获悉')
same_ref=re.compile(r'原来|刚才|唯一|同一|那(?:张|把|个|枚|只|支|件|块)')
aid=re.compile(r'学会|有人提示|请人翻译|借助|翻译器|译员|翻译软件|同传|口译|翻译后|翻译给|代译|帮.{0,6}翻译|闪回')

object_head=re.compile(r'^的?(?:那|这)?(?:一?(?:张|把|个|只|支|枚|件|块|封))?')
negated=re.compile(r'打算|准备把|计划|本想|想要|试图|考虑|不想|想烧|没(?:烧|砸|撕|销毁|修复)|差点|险些|没有|没能|没把|未曾|并未|并非|不曾|不打算|未遂')

def lost_object(line):
    for sentence in re.split('[。！？；]',line):
        # A verb can precede its object, or follow a reference across a comma.
        if '唯一' not in sentence:
            continue
        clauses=re.split('[，,]',sentence)
        for index,clause in enumerate(clauses):
            if '唯一' not in clause:
                continue
            action=loss.search(clause)
            if not action:
                following=clauses[index+1] if index+1<len(clauses) else ''
                carried = re.search(r'[把将][^，,]+(?:凑到|投入|放入|丢进|扔进)',clause) and loss.match(re.sub(r'^(随即|接着|随后|立刻)', '', following.strip()))
                if not (carried or re.search('它|该物',following)) or not loss.search(following) or negated.search(following):
                    continue
            if negated.search(clause):
                continue
            start=clause.index('唯一')+2
            end=action.start() if action and start<=action.start() else None
            phrase=object_head.sub('',clause[start:end])
            name=re.split(r'[、： ]|凑到|放入|投入|丢进|当场|点燃|扔进',phrase)[0]
            return re.sub(r'(?:被|已经|已|给|都|也|就)+$','',name)[:8]
    return ''

def repair_evidence(rows,start,end,obj):
    # Resolve a pronoun only against the immediately preceding clause.
    other=re.compile(r'另一(?:张|把|个|只|枚|件|支|块|封)?'+re.escape(obj))
    evidence=[]
    last=None
    for n in range(start,end+1):
        for part in re.split('[。！？；，,]',rows[n]):
            if not part.strip():
                continue
            same=obj in part and not other.search(part)
            if other.search(part) and re.search('准备|备好|替换|改用',part) and not negated.search(part):
                evidence.append(n)
            elif repair.search(part) and not negated.search(part):
                if same:
                    evidence.append(n)
                elif last is not None and '它' in part:
                    evidence.extend([last,n])
            last=n if same else None
    return evidence

def helped(row,actor):
    if not aid.search(row):
        return False
    return actor in row or bool(re.search('给[他她]听|为[他她]翻译|帮[他她]翻译',row))

def inspect(text):
    rows=re.split(r'\r\n|\r|\n',text)
    out=[]
    def record(kind,label,reason,numbers):
        refs=[dict(line=j+1,text=rows[j]) for j in sorted(set(numbers))]
        out.append(dict(kind=kind,label=label,reason=reason,evidence=refs))
    for i,line in enumerate(rows):
        current=after_recall(line)
        sentences=re.split('[。！？；]',current) if not has_recall(current) else []
        for obj in dict.fromkeys(filter(None,map(lost_object,sentences))):
            for j in range(i+1,len(rows)):
                cur=after_recall(rows[j])
                if obj not in cur or has_recall(cur) or not re.search('完好|完整|原来那|原封不动',cur):continue
                if re.search(r'(?:并非|不是|并不是|非)(?:原来|那一|那[张把枚件支只块]|同一|刚才)',cur):
                    continue
                counter=repair_evidence(rows,i,j,obj)
                same=bool(same_ref.search(cur))
                level='需澄清' if counter or not same else '直接冲突候选'
                record(level,obj+' · 物件状态','核对是否为同一物件、同一时间线以及有无修复或替换。',[i,j,*counter])
        seen=set()
        previous=''
        for sentence in re.split('[。！？；]',line):
            subject=re.match(r'^([一-鿿]{2,4}?)(?:站在|坐在|走进|来到)',previous)
            if subject and not re.search(r'和|与|跟|、|一起|两人|同行|身边|旁边|对面|身后|身旁|面前|身前',previous):
                sentence=re.sub(r'^[他她](?=从没|从未|不懂|看不懂)',subject[1],sentence)
            previous=sentence
            unable=re.search(r'([一-鿿]{2,4}?)(?:从未|从没|不会|看不懂|不懂|不具备)(?:学过|使用|任何)?([^，。； 、]{2,7})',sentence)
            if not unable:continue
            actor,ability=unable.groups()
            actor=re.sub(r'^(?:可是|但是|然而|原来|只是|其实)(?=.{2})','',actor)
            if (actor,ability) in seen:continue
            seen.add((actor,ability))
            for j in range(i+1,len(rows)):
                cur=rows[j]
                if actor not in cur or ability not in cur:continue
                action=next((part for part in re.split('[。！？；]',cur)
                             if actor in part and re.search('译|熟练|读懂|精通',part)),None)
                if not action:continue
                if re.search(r'(?:听|让|请|看着|由)[一-鿿]{1,6}翻译',action) and not re.search('读懂|精通|熟练',action):continue
                if re.search('无法|没能|不能|未能|翻译失败|不懂怎么|试图|没有翻译|拒绝翻译|未曾翻译',action):continue
                counter=[n for n in range(i+1,j+1) if helped(rows[n],actor)]
                record('需澄清' if counter else '直接冲突候选',actor+' · '+ability,'核对能力限制和后续行为之间有无学习过程或辅助条件。',[i,j,*counter])
        if has_recall(current):
            terms=[]
            for clause in re.split('[。！？；，,]',current):
                if not witness.search(clause) or re.search(r'(?:没有|未曾|并未|没能|没|无法|未)(?:能|曾)?(?:看清|看见|听清|听见|得知|读到|获悉)',clause):
                    continue
                terms.extend(re.findall('[“「‘]([^”」’]{1,24})[”」’]',clause))
            for term in dict.fromkeys(terms):
                refs=[n for n in range(i) if term in rows[n]]
                if refs:
                    record('已有来源线索',term+' · 知情时间','回放能解释信息来源。独处不排除间接观察。请作者核对目击时点与自述是否属实。',refs+[i])
    return out

def audit(answer,text):
    rows=re.split(r'\r\n|\r|\n',text)
    if rows and not rows[-1]:rows.pop()
    ids=set()
    unknown=[]
    variants=[]
    exact=[]
    seen=set()
    pairs={'“':'”','「':'」','『':'』','"':'"'}
    tokens=re.compile(r'(?<![a-zA-Z0-9_])L([0-9]+)(?![a-zA-Z0-9_])|[“”「」『』"\r\n]')
    link=re.compile(r'(?:[ \t*]*(?:中|写道|提到|原文|为|显示))?[ \t*：:（(]*')
    suffix=re.compile(r'[ \t]*(?:L([0-9]+)(?![a-zA-Z0-9_])|（L([0-9]+)）|\(L([0-9]+)\))')
    def number(value):
        digits=value.lstrip('0') or '0'
        return int(digits) if len(digits)<=12 else '行号过长'
    truncated=False
    units=set(re.findall(r'[0-9]"[ \t]+(?!L[0-9])\w+',text)) if '"' in answer else set()
    unit_pattern=re.compile(r'[0-9]"[ \t]+(?!L[0-9])\w+')
    next_open=re.compile(r'[ \t*：:（(]*[“「『"]')
    def markers(row):
        # ASCII quotes are symmetric. Inside a Chinese quotation they are literal.
        stack=[]
        last_ref=-1
        for m in tokens.finditer(row):
            ch=m[0]
            if m[1]:
                last_ref=m.end()
            elif ch=='"':
                i=m.start()
                while i and row[i-1]=='\\':i-=1
                if (m.start()-i)%2:continue
                if stack:
                    if stack[-1]!='"':continue
                    # Keep an inch mark within an English quote if the source
                    # contains that measurement and the quote continues.
                    if i and row[i-1].isdigit() and i!=last_ref:
                        unit=unit_pattern.match(row,i-1)
                        if unit and unit[0] in units and row.find('"',unit.end())>=0:
                            continue
                    stack.pop()
                else:
                    if i and row[i-1].isdigit() and i!=last_ref:continue
                    stack.append(ch)
                    yield m,True
                    continue
            elif stack and stack[-1]=='"':
                continue
            elif ch in pairs:
                stack.append(pairs[ch])
                yield m,True
                continue
            elif stack and ch==stack[-1]:
                stack.pop()
            yield m,False
    # Recover later references only when the enclosing quotation was never closed.
    def fragments(row):
        stack=[]
        for m,opening in markers(row):
            if opening:
                stack.append((pairs[m[0]],m.start()))
            elif stack and m[0]==stack[-1][0]:
                stack.pop()
        if not stack:
            yield row
            return
        start=0
        for m in tokens.finditer(row,stack[0][1]+1):
            if m[1] and next_open.match(row,m.end()):
                yield row[start:m.start()]
                start=m.start()
        yield row[start:]
    for row in (part for s in re.split(r'\r\n|\r|\n',answer) for part in fragments(s)):
        stack=[]
        last=None
        for m,opening in markers(row):
            if m[1]:
                if not stack:
                    n=number(m[1])
                    ids.add(n)
                    last=(n,m.end())
                continue
            char=m[0]
            if opening:
                if not stack:
                    start=m.end()
                    line=last[0] if last and link.fullmatch(row[last[1]:m.start()]) else None
                    last=None
                stack.append(pairs[char])
            elif stack and char==stack[-1]:
                stack.pop()
                if stack:continue
                quote=row[start:m.start()]
                if line is None:
                    tail=suffix.match(row,m.end())
                    if tail:
                        # In 「甲」L2「乙」 the marker belongs to the second quote.
                        following=next(tokens.finditer(row,tail.end()),None)
                        if not (tail[1] and following and following[0] in pairs and link.fullmatch(row[tail.end():following.start()])):
                            line=number(tail[tail.lastindex])
                if not quote or (line,quote) in seen:continue
                seen.add((line,quote))
                original=text if line is None else rows[line-1] if isinstance(line,int) and 0<line<=len(rows) else ''
                if quote in original:
                    if line is not None and any(c.isalnum() for c in quote):
                        if len(exact)<40:exact.append(dict(line=line,quote=quote))
                        else:truncated=True
                    continue
                unknown.append(quote)
                if line is None:continue
                candidate=re.sub(r'‘([^‘’]+)’',r'“\1”',quote)
                if candidate!=quote and candidate in original and '‘' not in candidate and '’' not in candidate:
                    variants.append(dict(line=line,quoted=quote,source=candidate))
        if stack:unknown.append(row[start-1:])
    valid=sorted(n for n in ids if isinstance(n,int) and 0<n<=len(rows))
    invalid=sorted(ids.difference(valid),key=lambda n:(isinstance(n,str),n))
    refs=[dict(line=n,text=rows[n-1]) for n in valid[:40]]
    return dict(refs=refs,exact=exact,exactTruncated=truncated,unmatched=list(dict.fromkeys(unknown)),variants=variants,outOfRange=invalid[:40])


def message_speech(rows,heads,types,actor,term):
    def kind(j):
        return types.get(str(j),types.get(j))
    words=r'(?:(?:临时)?(?:口令|密码|暗号)(?:是|为|[：:]))?[“「]?'+re.escape(term)+r'[”」]?(?:[，,].+)?[。！]?'
    inline=re.compile(re.escape(actor)+r'\s*[：:]\s*'+words)
    for j in range(heads[0]+1,heads[-1]):
        if kind(j) not in (None,'Dialogue'):continue
        if inline.fullmatch(rows[j].strip()):
            yield j
        elif re.fullmatch(words,rows[j].strip()):
            k=j-1
            while k>heads[0] and kind(k)=='Parenthetical':k-=1
            if kind(k) in (None,'Character') and rows[k].strip()==actor:
                yield k
                yield j


def removed_messages(rows,heads,types):
    """Only associate an explicit send/read pair inside the final flashback."""
    cut=heads[-1]
    marker=r'(?:\(FLASHBACK\)|（FLASHBACK）|[-—]\s*FLASHBACK|\sFLASHBACK)\s*$'
    in_recall=has_recall(rows[cut]) or bool(re.search(marker,rows[cut],re.I) and not re.search(r'\b(?:NOT|NO)\s+FLASHBACK',rows[cut],re.I))
    late=re.compile(r'事后|过后才|之后才|(?:进门|入场|放行|通关|开门)(?:后|[一二三四五六七八九十半两0-9]+(?:小时|分钟|秒|天)后)')
    if late.search(rows[cut]):return
    send=re.compile(r'([^，。！？；]*?)(?:给|向)(?:值班员|保安员|售票员|接线员)?([一-鿿]{2,4}?)(?:发送了?|发出(?:了)?|发来)(?:一条)?(?:文字消息|短信|消息)[：:]\s*(?:临时)?(?:口令|暗号|密码)(?:是|为|[：:])\s*[“「]?([\w-]{2,24})[”」]?[。！]?\s*')
    ended=re.compile(r'(?:回放|闪回)结束|回到现实|结束(?:回放|闪回)')
    for i in range(cut+1,len(rows)-1):
        if ended.search(rows[i]):break
        line=rows[i].strip()
        if has_recall(line):in_recall=True
        if not in_recall or late.search(line):continue
        line=re.sub(r'^(?:回放|闪回)[：:]\s*','',line)
        line=re.sub(r'^[一二三四五六七八九十半两0-9]+(?:小时|分钟|秒|天)前[，,]\s*','',line)
        # Polish Format may quote the complete SMS, not just the code word.
        quoted=re.fullmatch(r'(.+?(?:消息|短信)[：:]\s*)([“「"])(.+)([”」"])([。！]?)',line)
        if quoted:
            lead,opening,body,closing,punct=quoted.groups()
            if {'“':'”','「':'」','"':'"'}[opening]!=closing:continue
            line=lead+body+(punct if not body.endswith(('。','！')) else '')
        m=send.fullmatch(line)
        if not m:continue
        prefix,actor,term=m.groups()
        if re.search(r'没有|不曾|没能|无法|准备|打算|试图|假装|失败|草稿|计划|想要|考虑|差点|拒绝|本想|险些|并非|不要|并不|不愿|未能|未曾|不肯|并未|从未|从没',prefix):continue
        if re.search(r'(?:没|想|(?<![一-鿿])未|(?<=[一-鿿]{2})未)(?:再|曾|去|要|能|真的|亲自|立即|在手机上)*$',prefix):continue
        read=i+1
        if re.fullmatch(r'[^。！？；，]{0,18}手机(?:屏幕)?(?:亮屏|震动|振动|亮起){1,2}[。！]?',rows[read].strip()) and not ended.search(rows[read]):
            read+=1
        if read>=len(rows):continue
        receipt=rows[read].strip()
        if not re.match(re.escape(actor)+r'(?:已|已经)?(?:读完|看完|读到)(?:了)?(?:这条|该)?(?:短信|消息)(?:[，。！；]|$)',receipt):continue
        if late.search(receipt) or re.search(r'没看清|未看清|没能看清|未能看清|无法辨认|看不清|无法看清|并未读|没读懂|没看到|没看见|未看到|未读到',receipt):continue
        prior=list(message_speech(rows,heads,types,actor,term))
        if not prior:continue
        refs=[dict(line=j+1,text=rows[j]) for j in [*prior,cut,i,read]]
        yield dict(kind='随末场移除的依据',label=actor+' · '+term+' · 知情时间',
                   reason='删去回放将移除发送和读完消息的依据。请核对收信时间以及前文有无其他来源。',evidence=refs)


def without_last_scene(ep,checks=None):
    """Re-evaluate a prefix bounded by actual headings, never guessed prose."""
    text=ep['text']
    rows=re.split(r'\r\n|\r|\n',text)
    if rows and not rows[-1]:rows.pop()
    types=ep.get('types') or {}
    heads=[i for i,t in enumerate(rows) if types.get(str(i),types.get(i))=='Scene Heading']
    if len(heads)<2 or any(not rows[i].strip() for i in heads):
        return dict(available=False,reason='至少需要两个有标题的场头，请先核实段落类型。')
    cut=heads[-1]
    if not any(line.strip() for line in rows[cut+1:]):
        return dict(available=False,reason='末场没有正文，请先核实范围。')
    original=inspect(text) if checks is None else checks
    remaining=inspect('\n'.join(rows[:cut]))
    scenes=[dict(number=i+1,heading=rows[start],start=start+1,end=end)
            for i,(start,end) in enumerate(zip(heads,heads[1:]+[len(rows)]))]
    lost=list(removed_messages(rows,heads,types))
    for item in original:
        refs=item['evidence']
        if not any(r['line']>cut for r in refs):continue
        kept=[r for r in refs if r['line']<=cut]
        if item['kind']=='已有来源线索' and kept:
            other=any(r['kind']==item['kind'] and r['label']==item['label'] for r in remaining)
            reason='前文仍有同词线索，请核对目击者。' if other else '该回放不再提供解释，前文的信息来源需复核。'
        else:
            reason='本项引用了被移除的行，不能直接沿用原判断。'
        lost.append(dict(kind='随末场移除的依据',label=item['label'],reason=reason,evidence=refs))
    # Keep each removed source line while grouping repeated references to a term.
    grouped={}
    for item in lost:
        key=(item['label'],item['reason'])
        if key in grouped:
            prior=grouped[key]
            byline={ref['line']:ref for ref in prior['evidence']+item['evidence']}
            prior['evidence']=[byline[i] for i in sorted(byline)]
        else:
            grouped[key]=item
    return dict(available=True,scenes=scenes,remaining=remaining,lost=list(grouped.values()))
