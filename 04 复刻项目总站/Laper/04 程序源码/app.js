'use strict'
const $ = s => document.querySelector(s)
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const num = i => String(i+1).padStart(2,'0')
const paths = {
  menu:'M3 5h18M3 12h18M3 19h18', down:'m6 9 6 6 6-6', plus:'M12 4v16M4 12h16',
  out:'M12 15V3m-5 5 5-5 5 5M4 14v6h16v-6', star:'M10 3Q9 12 2 13q7 1 8 9 1-8 8-9-7-1-8-10ZM19 2v6m-3-3h6',
  script:'M5 2h10l4 4v16H5ZM14 2v5h5M9 11h6m-6 4h4', list:'M4 5h1m4 0h11M4 12h1m4 0h11M4 19h1m4 0h11',
  film:'M3 4h18v16H3zM7 4v16M17 4v16M3 9h4m10 0h4M3 15h4m10 0h4', undo:'m8 5-5 5 5 5M4 10h10q7 0 6 8',
  redo:'m16 5 5 5-5 5m4-5H10q-7 0-6 8', edit:'M4 15 16 3l5 5L9 20l-6 1zM13 6l5 5',
  people:'M16 21v-2a6 5 0 0 0-13 0v2M14 7a4.5 4.5 0 1 1-9 0 4.5 4.5 0 1 1 9 0M18 4q6 4 0 7m0 4q4 1 4 6',
  find:'M17 10A7 7 0 1 1 3 10a7 7 0 1 1 14 0Zm-2 5 6 6', send:'M12 20V4m-7 7 7-7 7 7',
  check:'m4 12 5 5L20 6', close:'M5 5l14 14M19 5 5 19', prev:'m14 5-7 7 7 7', next:'m10 5 7 7-7 7',
  book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14', target:'M12 3v18M3 12h18M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0Z',
  bulb:'M9 21h6m-6-4c0-4-4-4-4-9a7 6 0 0 1 14 0c0 5-4 5-4 9z'
}
const icon = name => name ? `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>` : ''
document.querySelectorAll('[data-icon]').forEach(n => n.outerHTML = icon(n.dataset.icon))
function btn(act, label, glyph='', cls='', id='', attrs='') {
  return `<button class="${cls}" data-act="${act}" data-id="${esc(id)}" ${attrs}>${icon(glyph)}${esc(label)}</button>`
}
const tool = (a,t,g,off=false) => btn(a,'',g,'','',`aria-label="${t}" title="${t}" ${off?'disabled':''}`)
const sample = `第1场  渡口候船厅  ·  内  ·  黄昏

海风从门缝里钻进来。墙上的电子钟停在了六点十七分。

林夏抱着一只旧相机，隔着蒙雾的玻璃，望向对岸的灯塔。

周屿：末班船已经走了。

林夏：我知道。我在等一盏灯。

周屿看向她手中的相机。背带上挂着一把生锈的铜钥匙。

周屿：这里的灯塔，十年前就熄了。

窗外，一束细长的光掠过海面。快门响了。

第2场  防波堤  ·  外  ·  黄昏

林夏蹲下身，翻开相机背面的旧照片。

林夏：照片里的人，是你吗？

周屿：那时候，我还没学会游泳。

第3场  旧值班室  ·  内  ·  夜

铜钥匙卡在锁里。周屿接过去，轻轻向上提了提。

门开了，桌上的收音机正播送十年前的天气预报。

第4场  灯塔顶层  ·  内  ·  黎明

林夏把相机架在窗台上，慢慢按下快门。

周屿：这一次，别忘了把我拍进去。`
const key = 'laper.screenwriting.0.1'
const demo = Core.project('潮汐来信',sample)
demo.notes = '一座停摆十年的灯塔，在末班船离开后突然亮起。'
demo.cards = {'林夏':'摄影师，带着父亲的遗物回到海岛。','周屿':'渡口管理员，记得十年前的那场风暴。'}
let db = {items:[demo],active:0}, previous, locked=false
try {
  previous = localStorage.getItem(key)
  if (previous) {
    const saved = JSON.parse(previous)
    if (!Array.isArray(saved.items) || !Number.isInteger(saved.active) || !saved.items[saved.active]) throw Error()
    db = {items:saved.items.map(p => Core.restore(JSON.stringify(p))), active:saved.active}
  }
} catch { locked=true }
let p = db.items[db.active], doc, scene=0, mode=0, tab=0, left=0, selected, query='', timer, accept
let task=0, busy=false, ticket=0, error='', editTarget
const dialog=$('#dialog')
const tasks=['剧情诊断','故事大纲','人物小传','开场戏','对白改写','自由提问']
function toast(text) {
  clearTimeout(timer)
  $('#toast').textContent=text
  $('#toast').classList.add('show')
  timer=setTimeout(()=>$('#toast').classList.remove('show'),3200)
}
function save() {
  try {
    if (locked || localStorage.getItem(key)!==previous) {locked=true; throw Error()}
    const value=JSON.stringify(db)
    localStorage.setItem(key,value)
    previous=value
    $('#state').innerHTML=icon('check')+'已保存到本机'
    $('#state').className=''
  } catch {
    $('#state').textContent='未保存 · 请导出'
    $('#state').className='warning'
    toast('存储已满或存在其他版本，请先导出备份再刷新。')
  }
}
function modal(title,body,fn,label='确定') {
  accept=fn
  dialog.innerHTML=`<form><div class="row"><h2>${esc(title)}</h2>${tool('close','关闭','close')}</div>${body}
  ${fn?`<div class="actions">${btn('close','取消')}<button class="primary" type="submit">${label}</button></div>`:''}</form>`
  dialog.querySelectorAll('[data-act]').forEach(b=>b.type='button')
  if (!dialog.open) dialog.showModal()
}
dialog.addEventListener('submit',e=>{
  e.preventDefault()
  try { if (accept && accept()!==false) dialog.close() }
  catch(err) {dialog.querySelector('#problem')?.remove();dialog.querySelector('form').insertAdjacentHTML('beforeend',`<p id="problem" class="warning">${esc(err.message)}</p>`)}
})
const curr=()=>doc.scenes[scene]
function refresh() {
  doc=Core.parse(p.text)
  p.marks=p.marks.filter(key=>{
    try{
      const [,i,raw,title]=JSON.parse(key)
      const line=doc.lines[i]
      return line && raw===line.raw && doc.scenes[line.scene].title===title
    }catch{return false}
  })
  scene=Math.min(scene,doc.scenes.length-1)
  $('#title').textContent=p.title
  $('#modes').innerHTML=['剧本','大纲','分镜'].map((t,i)=>btn('mode',t,['script','list','film'][i],mode===i?'active':'',i)).join('')
  sidebar()
  desk()
  panel()
  save()
}
function go(i,focus) {
  scene=i; selected=focus;mode=0
  if(editTarget?.scene!==i)editTarget=null
  document.body.className=''
  refresh()
  const el=$('#paper .chosen')
  if(el)el.scrollIntoView({block:'center'})
  else $('#viewport').scrollTop=0
}
function sidebar() {
  const names=[...new Set([...doc.people.keys(),...Object.keys(p.cards)])]
  $('#left').innerHTML=`<div class="row leftTitle"><strong>${left?'人物卡':'场景导航'}</strong>${tool(left?'person':'add',left?'添加人物':'添加场景','plus')}</div>
  <nav>${btn('left','场景','film',left?'':'active',0)}${btn('left','人物','people',left?'active':'',1)}</nav>
  <div class="scroll">${left ? names.map((name,i)=>btn('person',name+'  ·  '+(doc.people.get(name)?.size||0)+' 场','people','person',i)).join('') || '<p>点 + 添加人物</p>' :
  doc.scenes.map((s,i)=>{
    const [t,...meta]=s.title.replace(/^第.{1,6}场\s*/,'').split(/\s*·\s*/)
    return `<button data-act="go" data-id="${i}" class="scene ${i===scene?'current':''}"><b>${num(i)}</b><span>${esc(t||s.title)}<small>${esc([s.ep,...meta].filter(Boolean).join(' · ')||'场景 '+num(i))}</small></span></button>`
  }).join('')}</div>
  <div class="coast"></div><button data-act="projects" class="library">${icon('book')}我的项目 <small>${db.items.length}</small>${icon('next')}</button>`
}
function sourceId(body){
  const found=p.sources.indexOf(body)
  return found<0?p.sources.push(body)-1:found
}
const stale=s=>doc.scenes[s.scene]?.body!==p.sources[s.source]
function desk(){
  $('#tools').innerHTML=`<div>${tool('undo','撤销','undo',!p.past.length)}${tool('redo','重做','redo',!p.future.length)}${btn('original','原稿')}</div>
  <div>${mode===2?btn('build','拆分本场镜头','film'):btn('write','编辑全文','edit')}${btn('add','场景','plus')}</div>`
  const page=$('#paper')
  page.className=['script','outline','board'][mode]
  if(mode===0){
    page.innerHTML=`<div class="folio"><span>SCENE &nbsp; ${num(scene)}</span><span>${esc(p.title)}</span></div>`+curr().lines.map(l=>{
      if(!l.raw.trim())return '<div class="blank"></div>'
      const body=l.name?`<b>${esc(l.name)}</b>${esc(l.words)}`:esc(l.raw)
      return `<button data-act="line" data-id="${l.i}" class="line ${l.head?'heading':l.name?'speech':''} ${l.i===selected?'chosen':''}" title="点击修改这一行">${body}</button>`
    }).join('')+(!p.text.trim()?btn('write','开始写作','edit','outlineBtn'):'')+
    `<div class="after">${btn('append','添加段落','plus')}${scene+1<doc.scenes.length?btn('go','下一场','next','',scene+1):''}</div>`
  }else if(mode===1){
    page.innerHTML='<h2>场景大纲</h2>'+doc.scenes.map(s=>`<button class="block" data-act="go" data-id="${s.index}"><b>${esc(s.title)}</b><p>${esc(s.summary)}</p></button>`).join('')
  }else{
    page.innerHTML=`<h2>文字分镜</h2><div class="row"><strong>${esc(curr().title)}</strong>${btn('shot','新增镜头','plus')}</div>`+
    (p.shots.map((s,i)=>`<div class="block"><small>${num(i)}　${esc(s.title)} · ${esc(s.size)}</small>${stale(s)?'<b class="warning"> 原场已变 · 请复核</b>':''}<p>${esc(s.desc)}</p>${btn('shot','编辑','edit','',i)}${btn('removeShot','移除','','',i)}</div>`).join('')||'<p>从上方拆分当前场的文字镜头，或手动新增。</p>')
  }
  $('#stats').innerHTML=`<span>${p.text.replace(/\s/g,'').length} 字　·　${doc.people.size} 位发言人</span><div>${tool('prev','上一场','prev',!scene)}${num(scene)} / ${num(doc.scenes.length-1)}${tool('next','下一场','next',scene===doc.scenes.length-1)}</div>`
}
function panel(){
  $('#tabs').innerHTML=['AI 助手','核对','资料'].map((t,i)=>btn('tab',t,['star','find','book'][i],i===tab?'active':'',i)).join('')
  const box=$('#panel')
  if(tab===2){
    box.innerHTML=`<h3>故事资料</h3><p>记录世界观、道具与创作约定。前 400 字会随当前场交给本机助手。</p><textarea id="notes" rows="12" placeholder="写下故事设定…">${esc(p.notes)}</textarea><h3>人物卡</h3>${btn('person','新建人物','plus')}
    ${Object.keys(p.cards).map(name=>`<div class="block"><b>${esc(name)}</b><p>${esc(p.cards[name])}</p></div>`).join('')}`
    return
  }
  if(tab===1){
    box.innerHTML=`<h3>跨场核对</h3><p>查找人物、对白或道具。确认只作用于当前原句。</p><input id="query" placeholder="试试“铜钥匙”" value="${esc(query)}"><div id="results"></div>`
    results();return
  }
  box.innerHTML=`<div class="intro"><span class="spark">${icon('star')}</span><h3>编剧助手</h3><p>从当前场景出发，推敲你的故事。</p></div>
  <div class="choices">${tasks.map((t,i)=>btn('task',t,['target','list','people','film','edit','bulb'][i],task===i?'pick':'',i)).join('')}</div>
  <label class="context">${icon('script')}<span>${esc(curr().title)}</span></label>
  <div class="prompt"><textarea id="instruction" rows="4" maxlength="700" placeholder="例如，怎样让这一场的悬念更强？">${esc(p.instruction)}</textarea><div class="row"><small>本机模型</small>${busy?btn('cancel','取消'):btn('generate','生成','send','primary')}</div></div>
  ${error?`<p class="warning">${esc(error)}</p>`:''}
  ${busy?'<p role="status">正在本机创作…</p>':''}
  ${p.draft?`<div class="block"><b>创作草稿</b><p id="draft">${esc(p.draft)}</p>${btn('use','加入资料','plus')}${btn('paste','插入本场','edit')}${editTarget?btn('rewrite','预览改句'):''}</div>`:'<p class="hint">生成内容先存为草稿，正文由你决定。</p>'}`
}
const markKey=l=>JSON.stringify([query.trim(),l.i,l.raw,doc.scenes[l.scene].title])
function results(){
  const q=query.trim()
  const hits=q?doc.lines.filter(l=>l.raw.includes(q)):[]
  $('#results').innerHTML=`<p>${q?hits.length+' 处匹配':'输入关键词开始查找'}</p>`+hits.map(l=>`<div class="block">
   <small>${esc(doc.scenes[l.scene].title)}</small><p>${esc(l.raw)}</p>${btn('locate','定位','target','',l.i)}
   ${btn('mark',p.marks.includes(markKey(l))?'已核对':'确认','check',p.marks.includes(markKey(l))?'pick':'',l.i)}</div>`).join('')
}
function commit(text,at=scene){
  if(text!==p.text){
    p.past.push(p.text);p.past=p.past.slice(-20);p.future=[]
    p.text=text;editTarget=null
  }
  scene=at;selected=undefined;mode=0
  refresh()
}
function insert(text){
  const lines=p.text.split('\n')
  lines.splice(curr().start+curr().lines.length,0,text)
  commit(p.text?lines.join('\n'):text)
  $('#viewport').scrollTop=$('#viewport').scrollHeight
}
function activate(index){
  ticket++;busy=false;error='';editTarget=null;query=''
  db.active=index;p=db.items[index];left=0;tab=0
  if(dialog.open)dialog.close()
  go(0)
}
function addProject(item){
  db.items.push(item);activate(db.items.length-1)
}
function editLine(l,next=l.raw){
  const old=p.text
  modal('定向改稿',`<label>原句</label><p class="before">${esc(l.raw)}</p><label>新句<input id="replacement" value="${esc(next)}" required autofocus></label><p>仅替换第 ${l.i+1} 行，其他段落保持原样。</p>`,()=>{
    if(old!==p.text)throw Error('正文已变化，请重选。')
    commit(Core.replaceLine(old,l.i,l.raw,$('#replacement').value));go(l.scene,l.i)
  },'接受修改')
  dialog.querySelector('.actions').insertAdjacentHTML('afterbegin',btn('improve','AI 改写','star','',l.i))
}
async function generate(line){
  if(busy)return
  const id=++ticket, snapshot=p.text, at=scene, owner=p
  const intent=tasks[task]
  const target=line || (task===4 && editTarget?.scene===at?editTarget:null)
  const people=[...doc.people.keys()].filter(n=>curr().body.includes(n)).map(n=>[n,p.cards[n]||''])
  const prompt=`任务：${intent}。${p.instruction||'给出简短具体的创作建议。'}\n${target?'只输出改写后的单行，保留说话人和冒号。原句：'+target.raw:''}\n背景：${p.notes.slice(0,400)}\n人物：${JSON.stringify(people).slice(0,300)}\n当前场节选：${curr().body.slice(0,1300)}`
  busy=true;error='';panel()
  try{
    const res=await fetch('/draft',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({prompt}),signal:AbortSignal.timeout(70000)})
    const data=await res.json()
    if(ticket!==id)return
    if(!res.ok||!data.text)throw Error(data.error||'未生成，请重试。')
    if(owner!==p||snapshot!==p.text||at!==scene)throw Error('剧本或场景已变化，请重新生成。')
    p.draft=data.text;editTarget=target;save()
  }catch(e){if(ticket===id)error=e.message==='Failed to fetch'?'无法连接本机服务，请使用启动脚本打开。':e.message}
  finally{if(ticket===id){busy=false;panel();$('#draft')?.scrollIntoView({block:'nearest'})}}
}
function download(type){
  let value
  if(type==='csv'){
    if(!p.shots.length)return toast('请先在分镜页新增镜头。')
    value=Core.csv([['镜号','场次','景别','画面','复核'],...p.shots.map((s,i)=>[i+1,s.title,s.size,s.desc,stale(s)?'需复核':'一致'])])
  }else value=type==='txt'?p.text:type==='json'?JSON.stringify(p,null,2):Core.fdx(p.text)
  const link=document.createElement('a')
  link.download=p.title+'.'+type
  link.href=URL.createObjectURL(new Blob([value],{type:'application/octet-stream'}))
  link.click();setTimeout(()=>URL.revokeObjectURL(link.href),3000);dialog.close()
}
$('#importer').onchange=async e=>{
  const file=e.target.files[0];e.target.value=''
  if(!file)return
  try{
    let text=await file.text()
    if(/\.json$/i.test(file.name)){
      const item=Core.restore(text);item.title+=' · 副本';addProject(item);return
    }
    if(/\.fdx$/i.test(file.name)){
      const xml=new DOMParser().parseFromString(text,'application/xml')
      const rows=xml.querySelectorAll('FinalDraft > Content > Paragraph')
      if(!rows.length||xml.querySelector('parsererror')) throw Error()
      const lines=[]
      for(const row of rows){
        const t=[...row.querySelectorAll('Text')].map(x=>x.textContent).join('')
        if(row.getAttribute('Type')==='Dialogue'&&lines.length&&row.previousElementSibling?.getAttribute('Type')==='Character')lines[lines.length-1]+='：'+t
        else lines.push(t)
      }
      text=lines.join('\n')
    }else if(!/\.(txt|fountain)$/i.test(file.name))throw Error()
    if(!text.trim()||/[\u0000\uFFFD]/.test(text))throw Error()
    addProject(Core.project(file.name.replace(/\.[^.]+$/,'')||'导入剧本',text))
  }catch{if(dialog.open)dialog.close();toast('文件无法读取，原项目未改变。请检查格式或 UTF-8 编码。')}
}
document.addEventListener('input',e=>{
  const {id,value}=e.target
  if(id==='query'){query=value;results()}
  if(id==='notes'||id==='instruction'){p[id]=value;save()}
})
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-act]')
  if(!b)return
  e.preventDefault()
  const a=b.dataset.act, id=b.dataset.id, i=Number(id), l=doc.lines[i]
  if(['nav','side','closeSide'].includes(a)){document.body.className=a==='closeSide'?'':a;return}
  if(a==='projects')modal('我的项目',`<div class="actions">${btn('new','新建项目','plus','primary') }${btn('import','导入文件','script')}${btn('rename','改名','edit')}</div><p>支持 TXT、Fountain 文本、基础 FDX 和 JSON 备份。</p>${db.items.map((item,j)=>btn('open',item.title,j===db.active?'check':'script','project',j)).join('')}`)
  if(a==='open')activate(i)
  if(a==='close')dialog.close()
  if(a==='import')$('#importer').click()
  if(a==='rename'||a==='new')modal(a==='new'?'新建项目':'更改项目名称',`<label>项目名称<input id="name" required maxlength="80" autofocus value="${a==='new'?'':esc(p.title)}"></label>${a==='new'?'<label>初稿<textarea rows="10" id="source" placeholder="粘贴剧本，或先创建空白项目。以「第1场」或「INT. 」开始分场。"></textarea></label>':''}`,()=>{
    const name=$('#name').value.trim()
    if(!name)throw Error('请填写项目名称')
    if(a==='new')addProject(Core.project(name,$('#source').value))
    else{p.title=name;refresh()}
  })
  if(a==='mode'){mode=i;refresh();$('#viewport').scrollTop=0}
  if(a==='left'){left=i;sidebar()}
  if(a==='go')go(i)
  if(a==='prev'||a==='next')go(scene+(a==='prev'?-1:1))
  if(a==='tab'){tab=i;panel()}
  if(a==='line')editLine(l)
  if(a==='mark'){
    const k=markKey(l);p.marks=p.marks.includes(k)?p.marks.filter(m=>m!==k):p.marks.concat(k)
    save();results()
  }
  if(a==='locate')go(l.scene,i)
  if(a==='person'){
    const name=id!==''?[...new Set([...doc.people.keys(),...Object.keys(p.cards)])][i]:''
    const scenes=[...(doc.people.get(name)||[])]
    modal('人物资料',`<label>姓名<input id="character" required value="${esc(name)}" ${name?'readonly':''}></label><label>人物小传<textarea rows="6" id="bio">${esc(Object.hasOwn(p.cards,name)?p.cards[name]:'')}</textarea></label><div>${scenes.map(j=>btn('visit','第 '+num(j)+' 场','target','',j)).join('')}</div>`,()=>{
      const n=$('#character').value.trim()
      if(!n||(!name&&Object.hasOwn(p.cards,n)))throw Error('请使用未重复的姓名。')
      p.cards={...p.cards,[n]:$('#bio').value};refresh()
    },'保存人物')
  }
  if(a==='visit'){dialog.close();go(i)}
  if(a==='write'||a==='append'||a==='add'||a==='original'){
    const info={write:'编辑全文',append:'添加段落',add:'新增场景',original:'导入时的原稿'}
    const value=a==='write'?p.text:a==='original'?p.original:a==='add'?'第'+(doc.scenes.filter(s=>s.head).length+1)+'场  ':''
    modal(info[a],`<textarea id="editor" rows="${a==='add'?3:a==='append'?6:17}" ${a==='original'?'readonly':'autofocus'}>${esc(value)}</textarea><p>场头示例　 第1场  码头 · 外 · 夜　　对白示例　 林夏：你好。</p>`,()=>{
      const v=$('#editor').value
      if(a==='append')insert(v)
      else if(a==='add'){
        if(!Core.parse(v).scenes[0].head)throw Error('请以场次编号开头。')
        const text=(p.text?p.text+'\n\n':'')+v
        commit(text,Core.parse(text).scenes.length-1);document.body.className=''
      }else commit(v,0)
    },a==='original'?'恢复原稿':'保存')
  }
  if(a==='undo'||a==='redo'){
    const [from,to]=a==='undo'?[p.past,p.future]:[p.future,p.past]
    if(!from.length)return
    to.push(p.text);p.text=from.pop();editTarget=null;go(0)
  }
  if(a==='build'){
    if(p.shots.some(s=>s.scene===scene))return toast('本场已有镜头，可编辑或手动新增。')
    const rows=curr().lines.filter(x=>!x.head&&x.raw.trim())
    if(!rows.length)return toast('请先写入场景内容。')
    const source=sourceId(curr().body)
    rows.forEach((x,j)=>p.shots.push({scene,title:curr().title,source,size:x.name?'近景':j?'中景':'全景',desc:x.raw}))
    refresh()
  }
  if(a==='shot'){
    const shot=id===''?null:p.shots[i]
    modal('编辑镜头',`<label>对应场景<select id="where">${doc.scenes.map(s=>`<option value="${s.index}" ${s.index===(shot?.scene??scene)?'selected':''}>${esc(s.title)}</option>`).join('')}</select></label><label>景别<input required id="size" value="${esc(shot?.size||'中景')}"></label><label>画面<textarea required id="desc" rows="5">${esc(shot?.desc||'')}</textarea></label>`,()=>{
      const s=doc.scenes[Number($('#where').value)]
      p.shots[shot?i:p.shots.length]={title:s.title,source:sourceId(s.body),scene:s.index,size:$('#size').value,desc:$('#desc').value};refresh()
    },'确认并保存')
  }
  if(a==='removeShot')modal('移除这条镜头？','<p>剧本正文会保留。</p>',()=>{p.shots.splice(i,1);refresh()},'移除')
  if(a==='task'){if(busy)return;task=i;editTarget=null;panel();$('#instruction').focus()}
  if(a==='improve'){
    if(busy)return
    dialog.close();task=4;tab=0;document.body.className='side';generate(l)
  }
  if(a==='cancel'){ticket++;busy=false;error='已取消接收。模型可能仍在本机运行片刻。';panel()}
  if(a==='generate')generate()
  if(a==='paste')modal('把草稿加入本场末尾？',`<p>${esc(p.draft)}</p>`,()=>insert(p.draft),'插入')
  if(a==='use'){p.notes+='\n'+p.draft;tab=2;panel();save()}
  if(a==='rewrite'&&editTarget)editLine(editTarget,p.draft.replace(/\r?\n/g,' '))
  if(a==='export')modal('导出项目',[['json','完整项目备份 · JSON'],['txt','剧本原文 · TXT'],['fdx','基础剧本 · FDX'],['csv','文字分镜 · CSV']].map(([k,t])=>btn('download',t,'out','project',k)).join(''))
  if(a==='download')download(id)
})
refresh()
