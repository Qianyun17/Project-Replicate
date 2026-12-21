function episodeOrder(base,left,right,conflicts){
  const original=new Set(base),l=new Set(left),r=new Set(right)
  const shared=base.filter(id=>l.has(id)&&r.has(id))
  const kept=new Set(shared)
  const existing=list=>list.filter(id=>kept.has(id))
  const a=existing(left),b=existing(right)
  const equal=(x,y)=>x.length===y.length&&x.every((id,i)=>id===y[i])
  if(equal(left,right))return left
  const fail=()=>{conflicts.push('项目 / 分集排序');return [...new Set([...right,...left])]}
  if(!equal(a,b)&&!equal(a,shared)&&!equal(b,shared))return fail()
  const order=equal(a,shared)?b:a
  const positions=new Map(order.map((id,i)=>[id,i]))
  const slots=Array.from({length:order.length+1},()=>[])
  const added=new Set()
  for(const list of [left,right]){
    let group=[],prev
    for(const id of [...list,null]){
      if(id!==null&&!kept.has(id)){
        if(!original.has(id)){
          if(added.has(id))return fail()
          group.push(id);added.add(id)
        }
        continue
      }
      if(group.length){
        const i=prev===undefined?0:positions.get(prev)+1
        if((id??undefined)!==order[i])return fail()
        slots[i].push(group)
        group=[]
      }
      prev=id
    }
  }
  const result=[]
  for(let i=0;i<slots.length;i++){
    slots[i].sort((x,y)=>x[0]<y[0]?-1:1)
    for(const group of slots[i])for(const id of group)result.push(id)
    if(i<order.length)result.push(order[i])
  }
  // Keep deleted entries until the content merge has checked for concurrent edits.
  return result.concat(base.filter(id=>!kept.has(id)))
}

// Compare three revisions. Treat every episode body and its line types as one edit.
export function invalidPlaceIds(places=[]){
  const seen=new Set(),bad=new Set()
  for(const {id} of places){
    if(typeof id!=='string'||!id.trim()||seen.has(id))bad.add(id)
    seen.add(id)
  }
  return bad
}

export function validEpisodes(doc){
  if(!Array.isArray(doc?.episodes)||!doc.episodes.length)return false
  const ids=new Set()
  for(const ep of doc.episodes){
    if(typeof ep?.id!=='string'||!ep.id||/^[\s\x1c-\x1f\x85]|[\s\x1c-\x1f\x85]$/u.test(ep.id)||ep.id.includes('/')||ids.has(ep.id))return false
    ids.add(ep.id)
  }
  return true
}

export function reconcile(base,local,remote){
  if(![base,local,remote].every(validEpisodes)){
    return {doc:structuredClone(local),invalidEpisodes:true,conflicts:['分集编号无效或重复，无法自动合并。请保留草稿并核对分集。']}
  }
  const conflicts=[]
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
  const obj=x=>x!==null&&typeof x==='object'&&!Array.isArray(x)
  const merge=(a,l,r,path,thread=false)=>{
    if(same(l,r)||same(l,a))return r
    if(same(r,a))return l
    if([a,l,r].every(obj)){
      if(thread&&!a.closed&&((l.closed&&!same(r.items,a.items))||(r.closed&&!same(l.items,a.items)))){
        const describe=x=>(x.closed?'已解决':'讨论中')+' · '+x.items.join('\n')
        conflicts.push('讨论状态与回复发生冲突，请先核对最新讨论。\n本机草稿：'+describe(l)+'\n最新版本：'+describe(r))
        return r
      }
      if('text' in a&&'types' in a){
        const script=x=>[x.text,x.types,x.sceneKeys]
        if(!same(script(a),script(l))&&!same(script(a),script(r))&&!same(script(l),script(r))){
          conflicts.push(path+' / '+a.title+' · 正文和段落')
          return r
        }
      }
      const result={}
      for(const k of new Set([...Object.keys(a),...Object.keys(l),...Object.keys(r)])){
        if(['__proto__','constructor','prototype'].includes(k))continue
        const v=merge(a[k],l[k],r[k],path+' / '+k)
        if(v!==undefined)result[k]=v
      }
      return result
    }
    if([a,l,r].every(xs=>Array.isArray(xs)&&xs.every(x=>obj(x)&&x.id))){
      const ids=xs=>xs.map(x=>x.id)
      const [aa,ll,rr]=[a,l,r].map(ids)
      if([aa,ll,rr].some(ids=>ids.some(k=>typeof k!=='string'||!k.trim())||new Set(ids).size!==ids.length)){
        conflicts.push(path+' / 记录编号无效或重复，无法自动合并')
        return r
      }
      const sortChanged=xs=>!same(xs.filter(k=>aa.includes(k)),aa.filter(k=>xs.includes(k)))
      const episodes=path==='项目 / episodes'
      if(!episodes&&sortChanged(ll)&&sortChanged(rr)&&!same(ll,rr))conflicts.push(path+' / 排序')
      const maps=[a,l,r].map(xs=>new Map(xs.map(x=>[x.id,x])))
      if(episodes){
        const edited=new Map()
        for(const item of a){
          const local=maps[1].get(item.id),remote=maps[2].get(item.id)
          if((!local||!remote)&&(local||remote)&&!same(local||remote,item)){
            conflicts.push(path+' / '+item.id.slice(0,8)+' · 移除与编辑')
            edited.set(item.id,local||remote)
          }
        }
        if(edited.size){
          // This preview cannot be committed. Keep the edited copy at its original position.
          const keys=new Set([...aa,...ll,...rr])
          return [...keys].map(k=>edited.get(k)||merge(...maps.map(m=>m.get(k)),path+' / '+k.slice(0,8))).filter(Boolean)
        }
      }
      const order=episodes?episodeOrder(aa,ll,rr,conflicts):sortChanged(ll)?[...ll,...rr]:[...rr,...ll]
      return [...new Set(order)].map(k=>merge(...maps.map(m=>m.get(k)),path+' / '+k.slice(0,8),path==='项目 / comments')).filter(Boolean)
    }
    conflicts.push(path)
    return r
  }
  const doc=structuredClone(merge(base,local,remote,'项目'))
  if(!validEpisodes(doc)){
    return {doc:structuredClone(local),conflicts:['合并后没有可用分集，请保留草稿并核对两边移除的分集。']}
  }
  if(invalidPlaceIds(doc.places).size)conflicts.push('地点编号无效或重复，无法自动合并')
  for(const e of doc.episodes){
    const b=base.episodes.find(x=>x.id===e.id)
    if(b&&e.shots.some(x=>!x.sceneId)&&!same(b.sceneKeys,e.sceneKeys)){
      conflicts.push(e.title+' · 旧镜头需重新核对场次')
      continue
    }
    if(e.sceneKeys)syncShots(e)
    const seen=new Set()
    for(const shot of e.shots){
      if(shot.orphan)continue
      const ref=(shot.sceneId||shot.scene)+'/'+Number(shot.no)
      if(seen.has(ref))conflicts.push(e.title+' · 同场镜号重复，请修改镜号')
      seen.add(ref)
    }
  }
  syncPropScenes(doc)
  return {doc,conflicts}
}

export const names=['动作','场头','角色','括注','对白','转场','注释','字幕']
export const uid=()=>crypto.randomUUID()
export const lines=t=>t.split(/\r\n|\n|\r/)
export function episode(title,text=''){
  return {id:uid(),title,text,types:{},outline:'',beats:[],shots:[],reels:[],notes:[],selected:'',format:'Asian'}
}
export function project(title,first,mode='系列'){
  return {title,mode,episodes:[first],world:'',advisor:'',cover:'',knowledge:[],people:[],places:[],props:[],
    links:[],ideas:[],facts:[],timeline:[],comments:[],tasks:[],patches:[],chats:[],goal:1000}
}
const heading=/^(?:第?(\d+)[-.场、 ]+)?(内外景|内景|外景|[内外](?=[ .·])|(?:INT\.?\s*\/\s*EXT|EXT\.?\s*\/\s*INT)\.?(?=\s)|(?:INT|EXT)(?:\.(?![a-z0-9])|(?=\s)))\s*[-.·：:]?\s*(.+)$/i
const timeSuffix=/[\s·\-—]+(日|夜|晨|黄昏|凌晨|傍晚|白天|午|连续|稍后|片刻后|同时|(?:DAY|NIGHT)\s*[-—]\s*CONTINUOUS|(?:EARLY|LATE|NEXT|SAME|LATER THAT) (?:DAY|NIGHT|MORNING|AFTERNOON|EVENING)|SAME TIME|DAY|NIGHT|NOON|DAWN|DUSK|CONTINUOUS|MOMENTS LATER|LATER|SAME)$/i
function headingText(text){
  return text.replace(/^【\d+-(\d+)\s+((?:内外景|内景|外景)·.+)】$/u,'$1 $2')
}
function locationParts(rest){
  const relative=rest.match(/^(.+)·((?:(?:(?:[零一二三四五六七八九十百两数多0-9]+个?(?:日|天|周|月|年)(?:后|前)|次日|翌日|当天)(?:上午|早晨|下午|晚上|晚|夜|晨|日|傍晚|凌晨|中午|黄昏|\d{1,2}:\d{2}))|当晚))$/u)
  if(relative)return {place:relative[1],time:relative[2]}
  const dated=rest.match(/^(.+)·((?:\d{4}年)?\d{1,2}月\d{1,2}日(?:上午|早晨|下午|晚上|晚|\d{1,2}:\d{2}))$/u)
  if(dated)return {place:dated[1],time:dated[2]}
  const span=rest.match(/\s*[-—·]\s*((?:DAY|NIGHT)\s+(?:TO\s+(?:DAY|NIGHT)|\/\s*LATER))$/i)
  if(span&&span.index>0)
    return {place:rest.slice(0,span.index).trim(),time:span[1],legacy:rest.replace(timeSuffix,'').trim()}
  const tagged=rest.match(/(?:\s*-\s*|\s+)(?:\[[^\[\]\r\n]{1,64}\]|\([0-9]{4}\)|\/\s*DRIVING)$/i)
  if(tagged){
    const prefix=rest.slice(0,tagged.index)
    const suffix=prefix.match(timeSuffix)
    if(suffix&&suffix.index>0&&/[-—·]/.test(suffix[0]))
      return {place:prefix.slice(0,suffix.index).trim(),time:suffix[1],modifier:tagged[0],legacy:rest}
  }
  const modifier=rest.match(/(?:\s*[-—]\s*(?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前)|\s*(?:\((?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前)\)|（(?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前)）)|\s+(?:FLASHBACK|FLASHFORWARD|回放|闪回|闪前))$/i)?.[0]
  const body=modifier?rest.slice(0,-modifier.length):rest
  const match=body.match(timeSuffix)
  if(!match||/^(?:THE|A|AN)$/i.test(rest.slice(0,match.index))&&!/[-—·]/.test(match[0]))
    return {place:rest.replace(/[-—]$/,'').trim(),time:''}
  return {place:body.slice(0,match.index).trim(),time:match[1],...(modifier?{modifier}:{})}
}
const speaker=/^((?:[\p{Script=Han}·]{1,5}|[a-zA-Z][a-zA-Z .\-]{0,25}))(?:[（(]([^（）()]*(?:[）)][（(][^（）()]*)*)[）)])?[：:]/u
const section=/^第\s*([0-9零〇一二三四五六七八九十百]+)\s*集(?:$|[ \t：:·—-])/
const narration=/^(?:旁白|画外音|解说|VO|V\.O\.)[：:]/i
const shot=/^(?:镜头|特写|远景|全景|近景|中景|机位)[：:]/
const note=/^(?:回放|监控|时间|屏幕|画面|旁注|地点|说明|场景|音效|音乐|音响|声音|备注|作者|编剧|日期)[：:]/
const uncertain=/^(?:署名|未知|待定|不明|待确认)[：:]/
function place(text,existing){
  const parts=locationParts(headingText(text.trim()).match(heading)?.[3]||text)
  return parts.legacy&&existing?.has(parts.legacy)?parts.legacy:parts.place
}
function role(t){
  if(!t)return ['空行','Action']
  if(section.test(t))return ['集标题','Action']
  if(/^标题[：:]/.test(t))return ['标题','Action']
  if(heading.test(headingText(t))){
    if(/^(?:INT|EXT|内|外)\s+.+[。！？!?\.]$/i.test(t))return ['动作','Action']
    return ['场头','Scene Heading']
  }
  if(/^[（(].+[)）]$/.test(t))return ['括注','Parenthetical']
  if(/^(切至|淡入|淡出|CUT TO|FADE OUT)/i.test(t))return ['转场','Transition']
  if(/^字幕[：:]/.test(t))return ['字幕','Subtitle']
  if(/^\/\//.test(t))return ['注释','Annotation']
  if(narration.test(t))return ['旁白','Action']
  if(shot.test(t))return ['镜头说明','Action']
  if(note.test(t))return ['说明','Action']
  if(uncertain.test(t))return ['未分类','Action']
  if(speaker.test(t))return ['对白','Dialogue']
  if(/^[A-Z][A-Z ]+(?:\s*\([^)]*\))?$/.test(t))return ['角色','Character']
  if(/^[^：:]{1,20}[：:]/.test(t))return ['未分类','Action']
  return ['动作','Action']
}
export function classify(t){return role(t.trim())[1]}

// Offsets are UTF-16 indices. Display offsets account for textarea newline folding.
export function parseScript(source,people=[]){
  const known=new Map()
  for(const person of people){
    for(const value of new Set([person.name,person.alias])){
      const label=value?.trim()
      if(label&&/^\p{Script=Han}{2,12}$/u.test(label))known.set(label,(known.get(label)||0)+1)
    }
  }
  const result=[]
  let scene=null,episode='',number=0,displayStart=0,cueSpeaker=''
  for(const m of source.matchAll(/([^\r\n]*)(\r\n|\r|\n|$)/g)){
    if(!m[0])break
    const [,text,eol]=m,t=text.trim(),start=m.index
    let [kind,type]=role(t)
    if(kind==='动作'&&known.get(t)===1){
      kind='角色'
      type='Character'
    }
    const row={line:result.length+1,start,end:start+text.length,displayStart,text,eol,
      speaker:'',cue:'',dialogue:'',review:kind==='未分类'}
    if(kind==='集标题'){
      episode=t.match(section)[1]
      scene=null
      number=0
    }else if(kind==='场头'){
      const [,explicit,interior,rest]=headingText(t).match(heading)
      scene=explicit?Number(explicit):number+1
      number++
      row.interior=interior.replace(/\s*\/\s*/,'/')
      if(row.interior!==interior)row.rawInterior=interior
      Object.assign(row,locationParts(rest))
      row.review=!row.time||!row.place
    }
    if(kind==='角色'){
      cueSpeaker=t.replace(/[（(].*$/,'').trim()
      row.speaker=cueSpeaker
    }else if(kind==='对白'){
      const prefix=t.match(speaker)
      row.speaker=prefix[1].trim()
      row.cue=(prefix[2]||'').replace(/[）)][（(]/gu,'，')
      row.dialogue=t.slice(prefix[0].length)
      row.review=!row.dialogue.trim()
      cueSpeaker=''
    }else if(cueSpeaker && kind==='动作'){
      // A bare action after a cue can also be narrative. Keep uncertain lines for review.
      kind='未分类'
      row.review=true
      row.suggestedSpeaker=cueSpeaker
    }else if(kind!=='括注')cueSpeaker=''
    result.push({...row,episode,scene,kind,type})
    displayStart+=text.length+(eol?1:0)
  }
  return result
}

export function pasteText(raw,start,end,insert){
  return raw.slice(0,rawOffset(raw,start))+insert+raw.slice(rawOffset(raw,end))
}
// An old project is migrated from the scene order it had before any edit.
export function ensureAnchors(e){
  e.sceneKeys??={}
  const keys=[]
  for(const [line,type] of Object.entries(e.types)){
    if(type!=='Scene Heading')continue
    keys.push(e.sceneKeys[line]??=uid())
  }
  for(const shot of e.shots){
    if(shot.sceneId==null)shot.sceneId=keys[Number(shot.scene)-1]??uid()
  }
  syncShots(e)
}

function syncShots(e){
  const numbers=new Map(Object.values(e.sceneKeys).map((id,i)=>[id,String(i+1)]))
  for(const shot of [...e.shots,...(e.beats||[]).filter(b=>b.sceneId)]){
    const number=numbers.get(shot.sceneId)
    if(number){
      shot.scene=number
      delete shot.orphan
    }else{
      shot.scene=''
      shot.orphan=true
    }
  }
}

export function bindShot(e,shot,number){
  ensureAnchors(e)
  const key=Object.values(e.sceneKeys)[Number(number)-1]
  if(!key)throw Error('无法找到镜头对应的场景')
  shot.sceneId=key
  shot.scene=String(Number(number))
  delete shot.orphan
}

function remap(e,types,origin){
  const next={}
  for(const [line,type] of Object.entries(types)){
    if(type!=='Scene Heading')continue
    const old=origin(Number(line))
    next[line]=e.sceneKeys[old]??uid()
  }
  e.types=types
  e.sceneKeys=next
  syncShots(e)
}

export function setLineType(e,line,type){
  ensureAnchors(e)
  remap(e,{...e.types,[line]:type},i=>i)
}

export function orderParagraphs(ep,order){
  const rows=lines(ep.text),breaks=ep.text.match(/\r\n|\r|\n/g)||[]
  if(order.length!==rows.length||new Set(order).size!==rows.length||
     order.some(i=>!Number.isInteger(i)||i<0||i>=rows.length))throw Error('段落顺序无效，请重新排列')
  ensureAnchors(ep)
  const types={}
  ep.text=order.map((from,i)=>{
    if(ep.types[from])types[i]=ep.types[from]
    return rows[from]+(breaks[i]||'')
  }).join('')
  remap(ep,types,i=>order[i])
}

export function swapLines(e,n,j){
  ensureAnchors(e)
  const text=lines(e.text),ends=e.text.match(/\r\n|\n|\r/g)||[]
  ;[text[n],text[j]]=[text[j],text[n]]
  e.text=text.map((t,i)=>t+(ends[i]||'')).join('')
  remap(e,{...e.types,[n]:e.types[j]||'Action',[j]:e.types[n]||'Action'},i=>i===n?j:i===j?n:i)
}

export function format(ep,confirmed=new Set(),people=[],preserved=new Set(),overrides=new Map()){
  ensureAnchors(ep)
  const types=Object.fromEntries(parseScript(ep.text,people).map(r=>[
    r.line-1,preserved.has(r.line)?(ep.types[r.line-1]||'Action'):overrides.get(r.line)??(r.suggestedSpeaker && confirmed.has(r.line)?'Dialogue':r.type)
  ]))
  types[lines(ep.text).length-1]??='Action'
  remap(ep,types,i=>i)
}
// Fold ASCII in screenplay cues without changing text or UTF-16 offsets.
const castKey=s=>s.replace(/[a-z]/g,c=>c.toUpperCase())
function castIndex(people,actors,aliases){
  const owners=new Map()
  function add(label,name){
    if(!label||!name)return
    label=castKey(label)
    if(!owners.has(label))owners.set(label,new Set())
    owners.get(label).add(name)
  }
  for(const p of people){
    add(p.name,p.name)
    add(p.alias,p.name)
  }
  for(const [name,label] of aliases)add(label,name)
  for(const name of actors.keys())if(!owners.has(castKey(name)))add(name,name)
  const byInitial=new Map()
  for(const label of owners.keys()){
    if(!byInitial.has(label[0]))byInitial.set(label[0],[])
    byInitial.get(label[0]).push(label)
  }
  for(const labels of byInitial.values())labels.sort((a,b)=>b.length-a.length)
  const latin=c=>!!c&&/[a-zA-Z0-9_]/.test(c)
  const join=c=>!!c&&/[-'’]/.test(c)
  function boundary(t,i,dir){
    return latin(t[i])||(join(t[i])&&latin(t[i+dir]))
  }
  function scan(text,found,unclear){
    text=castKey(text)
    for(let i=0;i<text.length;){
      const match=byInitial.get(text[i])?.find(n=>text.startsWith(n,i)&&
        !(latin(n[0])&&boundary(text,i-1,-1))&&
        !(latin(n.at(-1))&&boundary(text,i+n.length,1)))
      if(!match){i++;continue}
      const names=owners.get(match)
      if(names.size===1)found.add(names.values().next().value)
      else unclear.set(match,{label:match,choices:[...names]})
      i+=match.length
    }
  }
  return scan
}

// Keep textarea offsets in UTF-16. Count visible graphemes separately.
const segmenter=typeof Intl.Segmenter==='function'?new Intl.Segmenter('zh',{granularity:'grapheme'}):null
export function scriptLength(text){
  if(/^[\x00-\x7f\u3000-\u303f\u3400-\u9fff\uff00-\uffef]*$/.test(text))
    return text.replace(/\s/g,'').length
  if(!segmenter)return Array.from(text.replace(/\s/g,'')).length
  let count=0
  for(const {segment} of segmenter.segment(text))if(/\S/u.test(segment))count++
  return count
}


// Words and the writing goal have different units. Never use either for offsets.
export function scriptWords(text){
  let total=0, inWord=false
  for(const ch of text){
    if(/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(ch)){
      total++
      inWord=false
    }else if(/[\p{L}\p{N}]/u.test(ch)){
      if(!inWord)total++
      inWord=true
    }else if(!/[\p{M}'’._-]/u.test(ch)){
      inWord=false
    }
  }
  return total
}

export function analyse(ep,people=[]){
  const rows=lines(ep.text), scenes=[],actors=new Map(), aliases=new Map()
  const known=new Map()
  for(const row of people)for(const label of [row.name,row.alias]){
    if(!label)continue
    const key=castKey(label)
    if(!known.has(key))known.set(key,new Set())
    known.get(key).add(row.name)
  }
  let loc=0
  const endings=ep.text.match(/\r\n|\r|\n/g)||[]
  rows.forEach((line,i)=>{
    const t=line.trim(),type=ep.types[i]||'Action'
    if(type==='Scene Heading'){
      if(scenes.length)scenes.at(-1).end=loc
      scenes.push({id:ep.sceneKeys?.[i],number:scenes.length+1,slug:t,place:place(t),line:i,start:loc,end:ep.text.length})
    }
    const name=type==='Character'?t.replace(/[（(].*$/,'').trim():type==='Dialogue'?t.match(speaker)?.[1]:null
    if(name){
      const key=castKey(name)
      if(!known.has(key))known.set(key,new Set([name]))
      const candidates=known.get(key)
      if(candidates.size===1){
        const canonical=candidates.values().next().value
        if(!actors.has(canonical))actors.set(canonical,i+1)
      }
    }
    for(const m of t.matchAll(/([\p{L}]{1,5})[（(](?:外号|又名|别名)([^）)]+)[）)]/gu))aliases.set(m[1],m[2])
    loc+=line.length+(endings[i]?.length||0)
  })
  const scan=castIndex(people,actors,aliases)
  for(const [index,scene] of scenes.entries()){
    scene.text=ep.text.slice(scene.start,scene.end)
    const found=new Set(),mentioned=new Set(),unclear=new Map(),speaking=new Set(),actionNames=new Set()
    const end=scenes[index+1]?.line??rows.length
    for(let i=scene.line+1;i<end;i++){
      const type=ep.types[i]||'Action',text=rows[i].trim()
      if(type==='Dialogue'){
        const prefix=text.match(speaker)
        if(prefix){scan(prefix[1],found,unclear);scan(prefix[1],speaking,unclear)}
        scan(text.slice(prefix?.[0].length||0),mentioned,unclear)
      }else if(type==='Character'){
        const cue=text.replace(/[（(].*$/,'').trim()
        scan(cue,found,unclear)
        scan(cue,speaking,unclear)
      }
      else if(type==='Action'){scan(text,found,unclear);scan(text,actionNames,unclear)}
    }
    scene.speakers=[...speaking]
    scene.inAction=[...actionNames].filter(name=>!speaking.has(name))
    scene.people=[...found]
    scene.mentioned=[...mentioned].filter(n=>!found.has(n))
    scene.ambiguous=[...unclear.values()]
  }
  return {scenes,actors,aliases,count:scriptLength(ep.text)}
}
// The user-editable source records provenance. Compute live references separately.
export function locationSources(doc,english=false){
  const refs=new Map(),counts=new Map()
  for(const row of doc.places)counts.set(row.name,(counts.get(row.name)||0)+1)
  doc.episodes.forEach((ep,i)=>{
    lines(ep.text).forEach((line,j)=>{
      if(ep.types?.[j]!=='Scene Heading')return
      const key=place(line.trim(),counts)
      if(!key)return
      if(!refs.has(key))refs.set(key,[])
      refs.get(key).push((i+1)+' · '+ep.title+' L'+(j+1))
    })
  })
  return row=>{
    const live=refs.get(row.name)
    const label=!live?(english?'No matching headings':'当前无匹配场头'):
      counts.get(row.name)>1?(english?'Duplicate name, check headings':'同名地点，待核对'):
      (english?'Current headings: ':'当前场头　')+live.join(' / ')
    return label+(row.source?(english?' | Original source: ':' | 原始出处　')+row.source:'')
  }
}
export function indexProject(p,ep){
  const {scenes,actors,aliases}=analyse(ep,p.people)
  for(const [name,i] of actors){
    if(!p.people.some(r=>r.name===name||r.alias===name))p.people.push({id:uid(),name,alias:aliases.get(name)||'',source:ep.title+' L'+i})
  }
  const savedNames=new Set(p.places.map(r=>r.name))
  for(const s of scenes){
    const name=place(s.slug,savedNames)
    if(name&&!p.places.some(r=>r.name===name))p.places.push({id:uid(),name,source:ep.title+' L'+(s.line+1)})
  }
}

function targetOrdinal(instruction,unit){
  const token='[0-9零〇一二两三四五六七八九十百千万]+'
  const parts=Array.from(instruction.matchAll(new RegExp('第\\s*('+token+')\\s*'+unit,'gu')))
  if(parts.length>1||new RegExp('第\\s*'+token+'\\s*(?:[、，,~～—–-]|至|到|与|和)\\s*(?:第\\s*)?'+token+'\\s*'+unit).test(instruction))
    throw Error('请只指定一集中的一场')
  if(!parts.length){
    if(new RegExp('第\\s*[A-Za-z０-９?？]+\\s*'+unit).test(instruction))throw Error('请核实目标编号')
    return null
  }
  const raw=parts[0][1]
  const digit=x=>'零一二三四五六七八九'.indexOf(x)
  let n
  if(/^\d+$/.test(raw))n=Number(raw)
  else if(/^[一二两三四五六七八九]$/.test(raw))n=digit(raw.replace('两','二'))
  else if(/^[一二三四五六七八九]?十[一二三四五六七八九]?$/.test(raw)){
    const [tens,ones]=raw.split('十')
    n=(tens?digit(tens):1)*10+(ones?digit(ones):0)
  }
  if(!Number.isSafeInteger(n)||n<1)throw Error('无法核实目标，请用明确的数字指定集号和场号')
  return n
}

function ordinalSource(request){
  return request.replace(/「[^」]*」|“[^”]*”|"[^"]*"/gu,' ')
}
export function episodeTarget(doc,request){
  const instruction=ordinalSource(request)
  const index=targetOrdinal(instruction,'集')
  if(index==null)return null
  const dest=doc.episodes[index-1]
  if(!dest)throw Error('未找到目标集，未修改正文')
  for(const item of doc.episodes){
    const title=item.title.trim()
    const label=title.match(/^第\s*([0-9零〇一二两三四五六七八九十百]+)\s*集(?:$|[\s·:：—-])/u)?.[1]||
      title.match(/^([0-9零〇一二两三四五六七八九十百]+)$/u)?.[1]
    if(!label)continue
    const named=targetOrdinal('第'+label+'集','集')
    if((named===index)!==(item===dest))throw Error('集名编号与列表顺序不一致，请先打开目标集并省略集号')
  }
  return dest
}
function patchInstruction(request){
  const source=ordinalSource(request)
  if(/只读|不要改|只(?:给|提|做)建议|禁止修改|勿改|(?:不|别|勿|禁止|无需|暂缓|取消|不要|不许|不可|不准|暂不|避免)\s*(?:直接|实际|真的|立即|自动|执行|进行)?\s*(?:写|改|修改|替换|保存|提交|应用|变更|动原稿)|(?:仅|只)(?:需|要|做|作|供)?\s*(?:核对|预览|审|检查|比较|看|分析|诊断|建议|模拟|演示|讨论|展示|对比|说明|反馈|测试)/u.test(source))return null
  const literal=/^(?:请)?(?:把|将|在)?\s*(?:第?\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[集场][，,\s]*){0,2}(?:把|将)?\s*[「“"][^」”"\r\n]+[」”"]\s*(?:改为|改成|换成)\s*[「“"][^」”"\r\n]+[」”"]\s*[。！!]?$/u.test(request.trim())
  if(!literal&&!/写入|写回|直接修改|直接替换|替换为|替换成/.test(source))return null
  const marker=/第?\s*([0-9零〇一二两三四五六七八九十百千万]+)\s*([集场])/gu
  if(/(?:除外|以外|之外|除了|排除|以免|并非|不是|而非|其余|其他集|其它集|上[一个]?集|下[一个]?集|末集|最后一集|本集以外)|[０-９]+[集场]|[.．+\-、，,~～—–至到与和及或]\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[集场]/u.test(source))
    throw Error('请只指定一集中的一场，使用第几集、第几场')
  return source.replace(marker,(_,number,unit)=>'第'+number+unit)
}
export function directedPatch(doc,episode,request,revision){
  const instruction=patchInstruction(request)
  if(!instruction)return null
  const edits=Array.from(request.matchAll(/[「“"]([^」”"\r\n]+)[」”"]\s*(?:精确|只|直接)?(?:替换为|替换成|改为|改成|换成|→)\s*[「“"]([^」”"\r\n]+)[」”"]/gu))
  if(!edits.length)return null
  if(edits.length!==1||/[「」“”"]/.test(instruction))throw Error('请一次指定一处完整的替换')
  const match=edits[0]
  if(/[「」“”"]/.test(request.replace(match[0],'')))throw Error('请仅为原句和新句加引号')
  const index=targetOrdinal(instruction,'集')
  const dest=index?episodeTarget(doc,instruction):episode
  if(!dest)throw Error('未找到目标集，未修改正文')
  const number=targetOrdinal(instruction,'场')
  const s=number?analyse(dest,doc.people).scenes[number-1]:null
  if(number&&!s)throw Error('未找到指定场次，请先整理场头')
  const segment=s?s.text:dest.text
  const start=segment.indexOf(match[1])
  if(start===-1||segment.lastIndexOf(match[1])!==start)throw Error('指定范围内原句不唯一或不存在，请重新选择')
  const offset=(s?.start||0)+start
  const line=lines(dest.text.slice(0,offset))
  const requested=request.slice(0,match.index).trim()
    .replace(/^(?:请)?(?:直接修改|直接替换|将|把|在)?\s*/u,'')
    .replace(/^(?:第?\s*[0-9零〇一二两三四五六七八九十百千万]+\s*[集场][，,\s]*)+/u,'')
    .replace(/^(?:中|里)$/u,'')
    .replace(/^(?:(?:中|里)?(?:将|把))?(?:角色|说话人)?[：:\s]*/u,'')
    .replace(/(?:的?(?:原句|台词|对白))?[：:\s]*$/u,'')
  if(requested){
    const row=line.length-1
    const inline=dest.types[row]!=='Dialogue'&&lines(dest.text)[row].match(/^([^：:\r\n]+)[：:]/u)
    let cue=row-1
    while(cue>=0&&['Parenthetical','Dialogue'].includes(dest.types[cue]))cue--
    const speaker=inline?.[1]?.trim()||
      (dest.types[row]==='Dialogue'&&dest.types[cue]==='Character'?line[cue]?.trim():'')
    if(!speaker||speaker!==requested)throw Error('角色与原句未能互相印证，请在原稿重新定位')
  }
  return {ep:dest.id,number,index:doc.episodes.indexOf(dest)+1,spec:{episodeId:dest.id,before:match[1],after:match[2],base:dest.text,offset,rev:revision}}
}

export function impact(p,ep,start,old,after=''){
  const scenes=analyse(ep,p.people).scenes
  const scene=scenes.find(s=>start>=s.start&&start<s.end)
  const entities=[...p.people,...p.props,...p.facts].flatMap(x=>[x.name,x.alias]).filter(x=>x&&scene?.text.includes(x))
  const objects=[...p.props.map(x=>x.name).filter(n=>old.includes(n)),
    ...Array.from(old.matchAll(/(?:唯一的?|那张|那把|那本|这张|这把|一张|一把)([\p{Script=Han}]{1,6}?(?:票|匙|伞|本|信|书|刀|枪|卡|证|戒指|照片|项链))/gu),m=>m[1])]
  const groups=new Map()
  for(const item of p.props){
    const name=item.name?.trim()
    if(!name||!(old.includes(name)||after.includes(name)))continue
    if(!groups.has(name))groups.set(name,[])
    groups.get(name).push(item)
  }
  const ambiguous=[...groups].filter(([,items])=>items.length>1)
  const uncertain=text=>ambiguous.some(([name])=>text.includes(name))
  const destroy=/烧|焚|熔|撕碎|毁|碎成|化为灰/
  const removesLoss=destroy.test(old)&&!destroy.test(after)
  const related=t=>objects.some(n=>t.includes(n))
  const results=[]
  for(const [name,items] of ambiguous){
    items.forEach((item,i)=>results.push({ep:ep.id,shared:true,ref:'同名道具 · '+name+' · '+(i+1),quote:[item.state,item.scene,item.body].filter(Boolean).join(' · ')||'暂无描述',decision:'需复核',reason:'同名道具无法仅凭名称判定，未改动资料'}))
  }
  for(const [index,e] of p.episodes.entries()){
    const origin={ep:e.id,episodeNumber:index+1,episodeTitle:e.title}
    for(const s of analyse(e,p.people).scenes){
      const target=e===ep&&s.number===scene?.number
      const quote=lines(s.text).find(t=>t.includes(old))||lines(s.text).find(related)||
        lines(s.text).find(t=>entities.some(n=>t.includes(n)))
      if(!target&&!quote)continue
      let decision='需复核',reason='共享人物或设定，尚无冲突证据'
      if(target){decision='本次改动';reason='仅替换选中的原句'}
      else if(uncertain(quote))reason='同名道具，请先核对具体物件'
      else if(removesLoss&&related(quote)){
        if(destroy.test(quote)){decision='必须调整';reason='下游原句仍引用已移除的损毁动作'}
        else{decision='无影响';reason='同一物件出现，未引用原损毁动作'}
      }else if(quote.includes(old))reason='相同原句再次出现，需核实是否同步'
      results.push({...origin,detail:'第'+s.number+'场 · '+s.slug,ref:e.title+' · '+s.slug,quote:quote||s.slug,decision,reason})
    }
    for(const r of e.shots){
      const t=[r.name,r.body].join(' ')
      const same=e===ep&&Number(r.scene)===scene?.number
      if(!same&&!related(t)&&!t.includes(old))continue
      const obsolete=removesLoss&&(related(t)||same)&&/烧|毁|火|焚|灰|熔/.test(t)
      const decision=uncertain(t)?'需复核':obsolete?'必须调整':removesLoss&&!related(t)?'无影响':'需复核'
      const reason=uncertain(t)?'同名道具，请先核对具体物件':obsolete?'镜头仍展示旧动作，请按新稿调整画面，待导演确认':decision==='无影响'?'同场但未引用原动作，保留画面限制':'核对台词、动作与画面'
      results.push({...origin,detail:'镜 '+r.scene+'-'+r.no,ref:e.title+' · 镜 '+r.scene+'-'+r.no,quote:r.name,shot:r.id,decision,reason})
    }
  }
  return results
}
export function patch(p,ep,{before,after,offset,base,rev,episodeId},current){
  if(episodeId!==undefined&&(ep.id!==episodeId||!p.episodes.includes(ep)||p.episodes.filter(x=>x.id===episodeId).length!==1))throw Error('目标分集已变，请重新预览')
  if(base!==ep.text||current!==rev)throw Error('版本变化，请重新预览')
  if(!before||!after||before===after||/[\r\n]/.test(before+after))throw Error('请选择一处单行文字，且新旧内容应不同')
  if(offset==null){
    offset=ep.text.indexOf(before)
    if(offset!==ep.text.lastIndexOf(before))throw Error('命中多处，请在正文选中唯一目标')
  }
  if(offset<0||ep.text.slice(offset,offset+before.length)!==before)throw Error('选区与原文不符')
  const refs=impact(p,ep,offset,before,after)
  const next=base.slice(0,offset)+after+base.slice(offset+before.length)
  if(next.slice(0,offset)+before+next.slice(offset+after.length)!==base)throw Error('越界修改')
  p.patches.unshift({id:uid(),ep:ep.id,episodeNumber:p.episodes.indexOf(ep)+1,episodeTitle:ep.title,offset,before,after,refs,rev,time:Date.now(),status:'已应用'})
  ep.text=next
  for(const e of p.episodes)for(const shot of e.shots)if(refs.some(r=>r.ep===e.id&&r.shot!=null&&r.shot===shot.id&&r.decision!=='无影响'))shot.review=true
}
// Only native Enter at the end of a nonempty paragraph gets a semantic continuation.
export function paragraphBreak(e,offset,value){
  const displayed=lines(e.text).join('\n')
  if(value!==displayed.slice(0,offset)+'\n'+displayed.slice(offset))return false
  const before=displayed.slice(0,offset).split('\n'),line=before.length-1
  if((displayed[offset]&&displayed[offset]!=='\n')||!before.at(-1).trim())return false
  ensureAnchors(e)
  const type=e.types[line]
  const types={}
  for(const [i,t] of Object.entries(e.types))types[+i+(+i>line?1:0)]=t
  types[line+1]=type==='Character'||type==='Parenthetical'?'Dialogue':'Action'
  const endings=e.text.match(/\r\n|\n|\r/g)||[]
  e.text=pasteText(e.text,offset,offset,endings[line]||endings.at(-1)||'\n')
  remap(e,types,i=>i>line?i-1:i)
  return true
}

export function restoreParagraphs(e,state){
  e.text=state.text
  e.types={...state.types}
  e.sceneKeys={...state.sceneKeys}
  syncShots(e)
}

export function revise(e,value,{verbatim=false,pastePoint=null}={}){
  ensureAnchors(e)
  const original=lines(e.text),updated=lines(value),endings=e.text.match(/\r\n|\n|\r/g)||[]
  const limit=Math.min(original.length,updated.length)
  let head=0,tail=0
  while(head<limit&&original[head]===updated[head])head++
  while(tail<limit&&original.at(-1-tail)===updated.at(-1-tail))tail++
  const shift=updated.length-original.length,types={}
  // A complete-line paste has an exact insertion position even among identical headings.
  let insertion=null
  if(verbatim&&shift>0&&Number.isInteger(pastePoint)){
    const at=rawOffset(e.text,pastePoint)
    const added=value.slice(at,at+value.length-e.text.length)
    if(e.text.slice(0,at)+added+e.text.slice(at)===value){
      const row=lines(e.text.slice(0,at)).length-1
      if((!at||/[\r\n]/.test(e.text[at-1]))&&/[\r\n]$/.test(added))insertion=row
      else if((at===e.text.length||/[\r\n]/.test(e.text[at]))&&/^[\r\n]/.test(added))insertion=row+1
    }
  }
  // Only a pure permutation of distinct, nonblank lines can carry their identity.
  let moved=null
  if(!shift&&limit-head-tail>1){
    const stop=limit-tail
    const from=original.slice(head,stop),to=updated.slice(head,stop)
    const positions=new Map(from.map((text,i)=>[text,head+i]))
    if(positions.size===from.length&&new Set(to).size===to.length&&
       to.every(text=>text.trim()&&positions.has(text))&&
       !original.some((text,i)=>(i<head||i>=stop)&&positions.has(text)))moved=positions
  }
  // A multi-line replacement can span untouched scene headings. Keep identity
  // only for stationary unique rows and edits with the same dialogue cue.
  const stationary=new Set()
  if(!moved&&!shift&&limit-head-tail>1){
    const counts=rows=>{
      const result=new Map()
      for(const text of rows)result.set(text,(result.get(text)||0)+1)
      return result
    }
    const before=counts(original),after=counts(updated)
    for(let i=head;i<limit-tail;i++){
      const a=original[i],b=updated[i]
      if(a===b&&a.trim()&&before.get(a)===1&&after.get(a)===1)stationary.add(i)
      if(e.types[i]==='Dialogue'&&!before.has(b)&&!after.has(a)){
        const cue=a.match(/^\s*[^：:\n]{1,40}[：:]/u)?.[0]
        if(cue&&b.startsWith(cue)&&b.slice(cue.length).trim())stationary.add(i)
      }
    }
  }
  const origin=i=>{
    if(moved&&i>=head&&i<limit-tail)return moved.get(updated[i])
    if(insertion!=null)return i<insertion?i:i<insertion+shift?null:i-shift
    const prefix=i<head, suffix=i>=updated.length-tail
    if(prefix&&suffix&&shift){
      // A repeated heading may match both edges. Use its following action if unique.
      const sameBody=j=>i+1<updated.length&&updated[i+1]===original[j+1]
      if(sameBody(i)!==sameBody(i-shift))return sameBody(i)?i:i-shift
      return null
    }
    if(prefix)return i
    if(suffix)return i-shift
    if(stationary.has(i)||(!shift&&limit-head-tail===1))return i
    return null
  }
  e.text=updated.map((t,i)=>{
    const old=origin(i)
    if(old!=null)types[i]=e.types[old]||'Action'
    else if(insertion==null&&i<head&&i>=updated.length-tail)types[i]=e.types[i]||'Action'
    else types[i]='Action'
    return t+(i===updated.length-1?'':endings[old]||endings[0]||'\n')
  }).join('')
  if(verbatim)e.text=value
  remap(e,types,origin)
}
export function rawOffset(text,index){let raw=index;for(const m of text.matchAll(/\r\n/g)){if(m.index>=raw)break;raw++}return raw}

export function bindBeat(ep,beat,number){
  ensureAnchors(ep)
  const key=Object.values(ep.sceneKeys)[Number(number)-1]
  if(!key)throw Error('找不到节拍对应的场次，请核对场号')
  beat.sceneId=key
  beat.scene=String(Number(number))
  delete beat.orphan
}

export function newPropRefs(ep,prop,hits){
  const seen=new Set((prop?.sceneRefs||[]).filter(ref=>ref.episode===ep.id).map(ref=>ref.sceneId))
  const keys=Object.values(ep.sceneKeys||{})
  const result=[]
  for(const n of new Set(hits.map(hit=>Number(hit.scene)))){
    const sceneId=keys[n-1]
    if(sceneId && seen.has(sceneId))continue
    result.push({episode:ep.id,sceneId,number:n})
  }
  return result
}

export function linkProp(ep,prop,hits){
  ensureAnchors(ep)
  const refs=newPropRefs(ep,prop,hits)
  if(!refs.length)return
  if(refs.some(ref=>!ref.sceneId))throw Error('请重新核对道具所在场次')
  if(!prop.sceneRefs){
    prop.manualScene=prop.scene||''
    prop.sceneRefs=[]
  }
  for(const {episode,sceneId} of refs)prop.sceneRefs.push({episode,sceneId})
}

export function syncPropScenes(doc){
  if(!doc.props?.some(r=>r.sceneRefs?.length))return
  const byId=new Map(),counts=new Map()
  for(const ep of doc.episodes){
    counts.set(ep.title,(counts.get(ep.title)||0)+1)
    byId.set(ep.id,{ep,numbers:new Map(Object.values(ep.sceneKeys||{}).map((id,i)=>[id,i+1]))})
  }
  for(const row of doc.props){
    if(!row.sceneRefs?.length)continue
    const labels=row.sceneRefs.map(ref=>{
      const target=byId.get(ref.episode)
      if(!target)return '待关联 · 分集 '+ref.episode+' · '+ref.sceneId
      const {ep,numbers}=target
      const title=counts.get(ep.title)>1?ep.title+' · '+ep.id:ep.title
      const n=numbers.get(ref.sceneId)
      return title+' · '+(n?'第 '+n+' 场':'待关联 · '+ref.sceneId)
    })
    row.scene=[row.manualScene,...labels].filter(Boolean).join('、')
  }
}

export function storyCandidates(doc,ep){
  const beats=[],props=new Map(),known=new Map()
  const key=s=>s.normalize('NFKC').trim().toLowerCase()
  for(const r of doc.props){
    if(!r.name?.trim())continue
    const k=key(r.name)
    if(!known.has(k))known.set(k,[])
    known.get(k).push(r)
  }
  const passages=[]
  for(const s of analyse(ep).scenes){
    lines(s.text).slice(1).forEach((raw,i)=>{
      const text=raw.trim(),line=s.line+i+1
      if(!text||text.startsWith('//'))return
      const cue=text.match(/^(?:节拍|转折|情节点)\s*[:：]\s*(.+)$/)
      const scene=String(s.number)
      const action=(ep.types[line]||'Action')==='Action'
      if(cue||action&&/(?:却发现|才发现|原来|没想到|突然|决定|不得不|终于|只好|因此|于是|反而)/.test(text)){
        const name=Array.from(cue?.[1]||text).slice(0,32).join('')
        if(!ep.beats.some(b=>String(b.scene)===scene&&(b.name===name||b.body===text))&&!beats.some(b=>b.scene===scene&&b.body===text))
          beats.push({scene,name,body:text,line:line+1})
      }
      const label=text.match(/^(?:道具|物件|服装)\s*[:：]\s*(.+)$/)
      const names=label?label[1].split(/[、，,；;]/):[]
      if(action)for(const m of text.matchAll(/(?:拿起|收起|捡起|放下|递出|取出|掏出|扔掉|握住|戴上|穿上|摘下|脱下|撕碎|打碎|藏起|交出)(?:了)?(?:[一这那][把支张枚件个只本封块条副双座])?([\p{Script=Han}A-Za-z0-9·]{1,15})(?=[，。！？；、\s]|$)/gu))names.push(m[1])
      for(const rawName of names){
        const name=rawName.trim(),k=key(name)
        if(name&&!props.has(k))props.set(k,{name:known.get(k)?.[0].name||name,hits:[],matches:known.get(k)||[]})
      }
      passages.push({text,scene,line:line+1})
    })
  }
  for(const [k,matches] of known)if(!props.has(k))props.set(k,{name:matches[0].name,hits:[],matches})
  for(const r of props.values()){
    const k=key(r.name)
    r.hits=passages.filter(x=>key(x.text).includes(k))
  }
  return {beats,props:[...props.values()].filter(x=>x.hits.length)}
}

// Each edit replaces one original line, never a moving index in the draft.
export function checkPolishShots(original){
  if(!Array.isArray(original.shots)||original.shots.some(s=>!s||typeof s!=='object'))throw Error('分镜数据不完整，请重新打开项目核对后再整理')
  if(!original.types||typeof original.types!=='object'||Array.isArray(original.types))
    throw Error('缺少段落类型，请恢复完整版本后再整理')
  const keys=original.sceneKeys??{},seen=new Set(),count=lines(original.text).length
  const invalid=()=>{throw Error('场景标识重复或失效，请先从历史记录恢复正常版本，再整理正文')}
  if(typeof keys!=='object'||Array.isArray(keys))invalid()
  for(const [line,type] of Object.entries(original.types)){
    if(type==='Scene Heading'&&(!/^(0|[1-9][0-9]*)$/.test(line)||Number(line)>=count))invalid()
  }
  for(const [line,id] of Object.entries(keys)){
    if(original.types[line]!=='Scene Heading'||typeof id!=='string'||!id.trim()||seen.has(id))invalid()
    seen.add(id)
  }
  const trial=structuredClone(original)
  ensureAnchors(trial)
  const lost=trial.shots.flatMap((shot,i)=>shot.orphan?[shot.no||i+1]:[])
  if(lost.length)throw Error('镜头 '+lost.join('、')+' 没有对应场景。请在分镜中选择全部场次，点击重新关联或编辑，指定场号。')
  return trial
}

function validAside(text){
  const stack=[]
  if(!text.startsWith('（')&&!text.startsWith('('))return false
  const chars=[...text]
  for(const [i,ch] of chars.entries()){
    if(ch==='（'||ch==='(')stack.push({end:ch==='（'?'）':')',content:false})
    else if(ch==='）'||ch===')'){
      const group=stack.pop()
      if(group?.end!==ch||!group.content)return false
      if(stack.length)stack.at(-1).content=true
    }else if(ch.trim()&&!/\p{Default_Ignorable_Code_Point}/u.test(ch)&&stack.length)stack.at(-1).content=true
    if(!stack.length)return i===chars.length-1
  }
  return false
}

export function polishDraft(original,edits){
  checkPolishShots(original)
  const fail=()=>{throw Error('整理提案的行号、类型或内容无效，未改动正文')}
  const rows=lines(original.text),breaks=original.text.match(/\r\n|\r|\n/g)||[]
  if(!Array.isArray(edits)||!edits.length||edits.length>rows.length)fail()
  const allowed=new Set(['Scene Heading','Action','Character','Dialogue','Parenthetical','Transition'])
  const changes=new Map()
  for(const edit of edits){
    if(!Array.isArray(edit)||edit.length!==2)fail()
    const [n,parts]=edit
    if(!Number.isInteger(n)||n<1||n>rows.length||changes.has(n-1)||!Array.isArray(parts)||!parts.length)fail()
    if(!rows[n-1].trim()||parts.length>800)fail()
    for(const part of parts){
      if(!Array.isArray(part)||part.length!==2||!allowed.has(part[0])||typeof part[1]!=='string'||
         !part[1].trim()||/[\r\n\0\u2028\u2029]/.test(part[1]))fail()
      if(part[0]==='Character'&&/[:：]/.test(part[1]))fail()
      if(part[0]==='Parenthetical'&&!validAside(part[1].trim()))fail()
      if(part[0]==='Scene Heading'&&!heading.test(headingText(part[1].trim())))fail()
    }
    const heads=parts.filter(([t])=>t==='Scene Heading').length
    if(heads>1||(original.types[n-1]==='Scene Heading'&&heads!==1))fail()
    changes.set(n-1,parts)
  }
  const draft=structuredClone(original),types={},origin=[],chunks=[]
  ensureAnchors(draft)
  rows.forEach((row,i)=>{
    const parts=changes.get(i)||[[original.types[i]||'Action',row]]
    parts.forEach(([type,text],j)=>{
      if(j)chunks.push(breaks[i]||breaks[0]||'\n')
      types[origin.length]=type
      origin.push(i)
      chunks.push(text)
    })
    if(breaks[i])chunks.push(breaks[i])
  })
  draft.text=chunks.join('')
  if(draft.text===original.text&&origin.every((_,i)=>types[i]===(original.types[i]||'Action')))
    throw Error('整理提案没有改动正文或段落类型')
  remap(draft,types,i=>origin[i])
  if(draft.shots.some((shot,i)=>!original.shots[i].orphan&&shot.orphan))fail()
  return draft
}

export function propList(rows,{query='',category=null,order=''}={}){
  const normalize=value=>String(value??'').normalize('NFKC').toLowerCase().trim()
  const needle=normalize(query)
  const result=rows.filter(r=>(category===null||normalize(r.category)===normalize(category))&&
    (!needle||[r.name,r.category,r.body,r.imageNote,r.scene,r.state].some(x=>normalize(x).includes(needle))))
  if(order==='asc'||order==='desc'){
    const sign=order==='asc'?1:-1
    result.sort((a,b)=>sign*normalize(a.name).localeCompare(normalize(b.name),'zh-CN',{numeric:true}))
  }
  return result
}
// Only undo warnings generated by this edit, and only after an exact round trip.
function reviewState(doc){
  return JSON.stringify(doc.episodes.map(e=>[e.id,e.title,e.text,e.types,e.sceneKeys,e.shots.map(({review,...rest})=>[rest,review])]))
}
async function stateDigest(text){
  if(!globalThis.crypto?.subtle)return null
  const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text))
  return Array.from(new Uint8Array(bytes),n=>n.toString(16).padStart(2,'0')).join('')
}
export async function reviewedPatch(doc,episode,spec,revision,stillCurrent,undo=null){
  const state=reviewState(doc)
  const digest=await stateDigest(state)
  const rows=JSON.parse(state)
  let restore=false
  if(digest&&undo?.priorDigest&&Array.isArray(undo.newWarnings)){
    const row=rows[doc.episodes.indexOf(episode)]
    row[2]=spec.base.slice(0,spec.offset)+spec.after+spec.base.slice(spec.offset+spec.before.length)
    let valid=true
    for(const [i,j,previous] of undo.newWarnings){
      const item=rows[i]?.[5]?.[j]
      if(item?.[1]!==true){valid=false;break}
      item[1]=previous
    }
    restore=valid&&await stateDigest(JSON.stringify(rows))===undo.priorDigest
  }
  if(!stillCurrent()||state!==reviewState(doc)||!doc.episodes.includes(episode)||undo&&!doc.patches.includes(undo))throw Error('稿件已变化，请重新预览')
  const flags=doc.episodes.map(e=>e.shots.map(s=>s.review))
  patch(doc,episode,spec,revision)
  const entry=doc.patches[0]
  if(restore){
    // Reverse impact may include extra shots. Restore their pre-undo flags as well.
    for(const [i,j,previous] of undo.newWarnings)flags[i][j]=previous
    doc.episodes.forEach((e,i)=>e.shots.forEach((s,j)=>{
      if(flags[i][j]==null)delete s.review
      else s.review=flags[i][j]
    }))
  }else if(digest){
    entry.priorDigest=digest
    entry.newWarnings=[]
    doc.episodes.forEach((e,i)=>e.shots.forEach((s,j)=>{
      if(s.review===true&&!flags[i][j])entry.newWarnings.push([i,j,flags[i][j]??null])
    }))
  }
}
