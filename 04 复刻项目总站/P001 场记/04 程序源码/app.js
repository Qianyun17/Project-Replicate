'use strict';
const $=id=>document.getElementById(id), key='changji.1';
const demoText=`第1场　旧码头 · 外 · 黄昏
薄雾贴着江面。渡轮熄了灯，雨沿着候船亭漏下来。
季禾把一枚铜钥匙放进沈川掌心。
季禾：过了今晚，别再回来。
沈川：你呢？
汽笛响起。季禾退到黄线外，没回答。

第2场　修表铺 · 内 · 夜
沈川用铜钥匙打开旧表柜，取出一封信。
沈川：原来她一直都知道。

第3场　渡轮 · 外 · 夜
季禾：我从没见过那枚铜钥匙。
她背过身，嘴角有一丝笑。

第4场　灯塔 · 内 · 黎明
沈川把铜钥匙挂回门后，推开窗。
江面传来两声短笛。`;
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const button=(action,label,arg='',cls='')=>`<button class="${cls}" data-op="${action}" data-arg="${esc(arg)}">${esc(label)}</button>`;
const num=i=>String(i+1).padStart(2,'0');
const speech=s=>s.match(/^\s*([^：:\s]{1,14})[：:]\s*(.+)/);
const heading=s=>/^\s*(?:第[一二三四五六七八九十百千万零〇两\d]+[场集幕]|场景?\s*\d+|(?:INT|EXT|INT\/EXT)\.|(?:SCENE|EP)\s*\d+|\d+[-－.]\d+(?:\s|$)|#{1,3}\s)/i.test(s);
function split(text){
 const lines=[], ends=[];
 for(const m of text.matchAll(/([^\r\n]*)(\r\n|\r|\n|$)/g)){
  if(m[0]){lines.push(m[1]);ends.push(m[2])}
 }
 return {lines,ends}
}
function create(name,text){
 return {name,original:text,...split(text),notes:{},links:[],shots:[],history:[],drafts:[],outline:'',version:0}
}
function example(){
 let x=create('雾港来信',demoText);
 x.notes[12]={type:'悬念',text:'核实她的动机',source:x.lines[12]};
 x.shots.push({line:8,source:x.lines[8],text:'特写 · 钥匙转动，柜锁弹开。'});
 return x
}
function validate(x){
 if(!x||typeof x.name!=='string'||typeof x.original!=='string'||!Array.isArray(x.lines)||!x.lines.length||!x.lines.some(s=>s.trim())||x.lines.some(s=>typeof s!=='string'||/[\r\n]/.test(s))||!Array.isArray(x.ends)||x.lines.length!==x.ends.length||x.ends.some(s=>!['','\n','\r','\r\n'].includes(s))||!Number.isSafeInteger(x.version)||!x.notes||typeof x.notes!=='object'||Array.isArray(x.notes)||typeof x.outline!=='string')throw Error('项目格式不符');
 for(const group of [x.shots,x.drafts,x.history]) if(!Array.isArray(group)||group.some(v=>!v||typeof v!=='object'))throw Error('项目记录损坏');
 const valid=i=>Number.isInteger(i)&&i>=0&&i<x.lines.length;
 if(x.shots.some(s=>!valid(s.line))||x.history.some(h=>!valid(h.line)||!Array.isArray(h.refs)||h.refs.some(r=>!valid(r.line))||typeof h.old!=='string'||/[\r\n]/.test(h.old))||Object.keys(x.notes).some(k=>!valid(+k)||!x.notes[k]))throw Error('引用编号无效');
 x.links??=[];
 if(!Array.isArray(x.links)||x.links.some(v=>!v||!valid(v.from)||!valid(v.to)))throw Error('引用关系无效');
 return x
}
let db=example(), mode='剧本', scene=0, line=2, scenes=[], term='铜钥匙',timer, busy=false;
try{const data=localStorage.getItem(key);if(data) {db=validate(JSON.parse(data));line=db.lines.findIndex(x=>x.trim());term=''}}catch{ $('save').textContent='未读取存档' }
function notify(msg){$('toast').textContent=msg;$('toast').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,3200)}
let disk;
try{disk=localStorage.getItem(key)}catch{}
function save(){
 try{if(localStorage.getItem(key)!==disk){$('save').textContent='其他窗口已更新，请导出备份';notify('已暂停覆盖。请导出当前项目，核对另一窗口。');return}const data=JSON.stringify(db);localStorage.setItem(key,data);disk=data;$('save').textContent='✓ 已存本机'}
 catch{$('save').textContent='存储失败，请导出';notify('本机空间不足或不可用，请导出项目备份')}
}
function popup(title,content,ok,submit){
 let m=$('modal');m.innerHTML='<div class="head"><b>'+esc(title)+'</b>'+button('close','关闭','','mini')+'</div>'+content+(ok?'<div class="row"><button id="ok" class="primary">'+esc(ok)+'</button></div>':'');
 if(ok)$('ok').onclick=submit;
 if(!m.open)m.showModal()
}
function index(){
 scenes=[];
 db.lines.forEach((s,i)=>{
  if(heading(s)||i===0)scenes.push({start:i,title:heading(s)?s.trim():'未分场原文'})
 });
 scenes.forEach((s,i)=>{s.end=scenes[i+1]?.start??db.lines.length});
 scene=locate(line)
}
function locate(i){return scenes.findLastIndex(s=>s.start<=i)}
const note=i=>db.notes[i]?.source===db.lines[i]?db.notes[i]:null;
const raw=()=>db.lines.map((s,i)=>s+db.ends[i]).join('');
const label=i=>scenes[locate(i)].title+' · L'+(i+1);
function infer(s){
 const known=s.match(/(?:「([^」]+)」|“([^”]+)”|《([^》]+)》)/);
 if(known)return known.slice(1).find(Boolean);
 for(const n of [4,3,2]){
  const tokens=Array.from(s).map((_,i)=>s.slice(i,i+n)).filter(t=>t.length===n&&/^[\p{Script=Han}a-zA-Z0-9]+$/u.test(t));
  const found=tokens.find(t=>db.lines.some((v,j)=>j!==line&&v.includes(t)));
  if(found)return found
 }
 return speech(s)?.[1]||''
}
function impact(query,at=line){
 let tokens=query.split(/[\s,，、]+/).filter(Boolean);
 const found=new Map(), queue=[at];
 const out=new Map();
 for(const link of db.links){
  if(!out.has(link.from))out.set(link.from,[]);
  out.get(link.from).push(link.to);
 }
 for(let pos=0;pos<queue.length;pos++){
  for(const to of out.get(queue[pos])||[]){
   if(to===at||found.has(to))continue;
   found.set(to,pos?'间接引用':'直接引用');
   queue.push(to)
  }
 }
 db.lines.forEach((s,i)=>{
  if(i!==at&&!found.has(i)&&tokens.some(t=>s.includes(t)))found.set(i,'关键词')
 });
 return [...found].sort(([a],[b])=>a-b).map(([i,why])=>({
  line:i,source:db.lines[i],kind:why+' · '+(note(i)?.type||(speech(db.lines[i])?'角色自述':'正文引用')),decision:''
 }))
}
function list(){
 const q=$('search').value.trim();
 $('count').textContent=scenes.length+' 段';
 $('scenes').innerHTML=scenes.map((s,i)=>{
  const part=db.lines.slice(s.start,s.end), found=part.findIndex(x=>x.includes(q));
  if(found<0)return '';
  const actors=[...new Set(part.map(v=>speech(v)?.[1]).filter(Boolean))].join('、');
  return `<button data-op="jump" data-arg="${s.start+found}" class="${i===scene?'active':''}">${esc(s.title)}<small>${esc(q?part[found].slice(0,34):actors||'无对白')} · ${part.filter(x=>x.trim()).length} 行</small></button>`
 }).join('')||'<p>未找到匹配行</p>'
}
function needsReview(v){
 return v.source!==db.lines[v.line]||db.history.some(h=>!h.undone&&h.version>(v.checked||0)&&h.refs.some(r=>r.line===v.line&&r.decision!=='无需修改'))
}
const current=()=>db.history.filter(h=>!h.undone).at(-1);
function render(scroll=false){
 index();list();$('title').textContent=db.name+'  ﹀';$('undo').disabled=!current();
 $('tabs').innerHTML=['剧本','场记','分镜','改动','助手'].map(t=>button('mode',t,t,mode===t?'active':'')).join('');
 let s=scenes[scene],html=`<div class="kicker">SCENE ${num(scene)} / ${String(scenes.length).padStart(2,'0')}　 ·　 V${db.version}</div><h1>${esc(s.title)}</h1>`;
 if(mode==='剧本'){
  html+='<div class="hint">选中一行查看前后引用，点击右侧定向改写</div><hr>';
  for(let i=s.start;i<s.end;i++){
   let text=db.lines[i],m=speech(text);
   if(i===s.start&&heading(text)){html+=button("line","编辑场次标题",i,"mini");continue}
   if(!text.trim()){html+='<br>';continue}
   html+=`<button data-op="line" id="l${i}" data-arg="${i}" class="line ${line===i?'selected':''}"><small>${num(i)}${db.notes[i]?' •':''}</small><span class="${m?'speech':''}">${m?'<strong>'+esc(m[1])+'</strong><q>'+esc(m[2])+'</q>':esc(text)}</span></button>`
  }
  html+='<hr><div class="row">'+button('append','＋ 续写本场')+button('original','原稿对照')+'</div>'
 }else if(mode==='场记'){
  html='<h2>人物与线索</h2><div class="row">'+[...new Set(db.lines.map(x=>speech(x)?.[1]).filter(Boolean))].map(n=>button('person',n,n)).join('')+'</div><h3>全稿标注</h3>';
  html+=Object.entries(db.notes).map(([i,n])=>button('jump',label(+i)+' · '+(note(+i)?n.type:'来源已变')+' · '+n.text,i,'item')).join('')||'<p>选中正文行，添加事实、角色自述或悬念。</p>';
  html+='<h3>大纲草稿</h3><textarea id="outline" rows="8">'+esc(db.outline)+'</textarea>'+button('outline','保存大纲')
 }else if(mode==='分镜'){
  html+=button('shot','＋ 为选中行添加镜头','','primary')+'<hr>';
  html+=db.shots.map((v,i)=>`<div class="card"><small>SHOT ${num(i)} · ${esc(label(v.line))}</small>${needsReview(v)?'<span class="badge">关联有改动 · 请复审</span>':''}<p>${esc(v.text)}</p><small>依据 · ${esc(v.source)}</small><div class="row">${button('jump','查原句',v.line)}${button('changeShot','编辑镜头',i)}${button('removeShot','移除',i)}</div></div>`).join('')||'还没有文字分镜'
 }else if(mode==='改动'){
  html='<h2>改稿记录</h2>'+button('original','查看原稿')+db.history.map((h,i)=>`<div class="card"><small>V${esc(h.version)} · ${esc(label(h.line))} · ${h.undone?'已撤销':'已采纳'}</small><del>${esc(h.old)}</del><ins>${esc(h.value)}</ins><p>检索词 · ${esc(h.term)||'未指定，关联未知'}</p>${h.undone?'':h.refs.map((r,j)=>review(r,i,j)).join('')}</div>`).reverse().join('')
 }else html=assistant();
 $('paper').innerHTML=html;
 side();
 if(scroll)$('paper').scrollTop=0;
 if(mode==='剧本')$('l'+line)?.scrollIntoView({block:'nearest'})
}
function review(r,i,j){
 const changed=db.lines[r.line]!==r.source;
 return `<div class="card"><small>${esc(label(r.line))} · ${esc(r.kind)}</small>${esc(r.source)}<div class="row">${button('jump','定位',r.line)}${changed?'<span class="badge">需重新核对</span>':button('review',r.decision||'待复核',i+','+j)}</div></div>`
}
function side(){
 let n=db.notes[line],text=db.lines[line];
 $('tools').innerHTML=`<div class="head"><b>改稿检查</b><small>L${line+1}</small></div><div class="card excerpt">${esc(text)}</div><div class="row">${button('edit','定向改写','','primary')}${button('note','标注场记')}</div>${n?'<p class="badge">'+esc(note(line)?n.type:'来源已变')+' · '+esc(n.text)+'</p>':''}<hr><h2>连锁影响</h2><input id="term" aria-label="线索" placeholder="输入道具、口令或人名" value="${esc(term)}"><div id="refs"></div>`;
 $('tools').insertAdjacentHTML('beforeend',button('bind','管理下游引用','','mini'));
 $('term').oninput=e=>{term=e.target.value;refs()};refs()
}
function refs(){
 let items=impact(term),shots=db.shots.filter(s=>s.line===line||items.some(r=>r.line===s.line));
 $('refs').innerHTML='<small>'+items.length+' 处关联 · '+shots.length+' 个镜头 · 已绑引用与关键词</small>'+
 items.map(r=>`<button class="item" data-op="jump" data-arg="${r.line}"><small>${esc(label(r.line))} · ${esc(r.kind)}</small>${esc(r.source)}</button>`).join('')+
 shots.map(s=>button('mode','镜头 · '+s.text,'分镜','item')).join('')+'<p class="hint">对白只表示角色说过。别名、隐喻和未命中的因果关系需另核。</p>'
}

function jump(i,keep=false){
 if(!keep)term='';
 line=i;mode='剧本';if(!term)term=infer(db.lines[line]);render(true)
}
function field(title,value,apply,extra=''){
 popup(title,extra+'<textarea id="value">'+esc(value)+'</textarea>','确认',()=>{
  const v=$('value').value;
  if(!v.trim())return $('value').focus();
  $('modal').close();apply(v);save();render()
 })
}
function edit(){
 const at=line,old=db.lines[at],version=db.version;
 field('仅修改 L'+(at+1),old,value=>{
  if(/[\r\n]/.test(value)||!value.trim()||value===old)return notify('请仅修改这一行，不能新增换行');
  const links=impact(term,at);
  popup('确认本次改动','<del>'+esc(old)+'</del><ins>'+esc(value)+'</ins><p>仅改这一行。其余 '+(db.lines.length-1)+' 行保留。</p><small>需复核的相关原句</small>'+links.map(r=>'<p>'+esc(label(r.line))+' · '+esc(r.kind)+'<br>'+esc(r.source)+'</p>').join('')+(links.length?'':'<p>未找到关联，不能排除潜在影响。</p>'),'应用改动',()=>{
   $('modal').close();
   if(version!==db.version||db.lines[at]!==old)return notify('版本已变，请重试');
   db.history.push({line:at,old,value,version:++db.version,term,refs:links});
   db.lines[at]=value;save();render();notify('已保存 · 在改动页逐条复核')
  })
 })
}
function insert(at,text){
 const part=split(text),offset=part.lines.length;
 if(at&&db.ends[at-1]==='')db.ends[at-1]='\n';
 if(at<db.lines.length&&!part.ends.at(-1))part.ends[offset-1]='\n';
 const shift=i=>i>=at?i+offset:i;
 db.notes=Object.fromEntries(Object.entries(db.notes).map(([i,v])=>[shift(+i),v]));
 for(const link of db.links){link.from=shift(link.from);link.to=shift(link.to)}
 for(const v of [...db.shots,...db.history,...db.history.flatMap(h=>h.refs)])v.line=shift(v.line);
 db.lines=db.lines.slice(0,at).concat(part.lines,db.lines.slice(at));
 db.ends=db.ends.slice(0,at).concat(part.ends,db.ends.slice(at));
 db.version++;jump(at)
}
function replace(x){
 if(!confirm('切换会替换当前本机存档。请先导出需要保留的项目。继续吗？'))return;
 db=x;request='';term='';$('search').value='';$('modal').close();save();jump(0)
}
function importDesk(){
 popup('导入剧本或恢复项目','<input id="name" placeholder="作品名称"><input type="file" id="file" accept=".txt,.json,.fountain"><textarea rows="9" id="source" placeholder="粘贴剧本，以第1场、第2场或 INT. / EXT. 开头"></textarea><div class="hint" id="info"></div>','打开项目',()=>{
  try{
   const text=originalFile??$('source').value;
   if(!text.trim())throw Error('请先输入剧本');
   const data=isJSON?validate(JSON.parse(text)):create($('name').value.trim()||'未命名剧本',text);
   replace(data)
  }catch(e){$('info').textContent=e.message}
 });
 let originalFile=null,isJSON=false;
 function preview(){
  let n=split($('source').value).lines.filter(heading).length;
  $('info').textContent=isJSON?'将恢复整个项目':n?'识别到 '+n+' 个场次或集标题':'未识别场次，保留原文为一段，可修改标题重新分场'
 }
 $('source').oninput=()=>{originalFile=null;isJSON=false;preview()};
 $('file').onchange=async e=>{
  const f=e.target.files[0];if(!f)return;
  isJSON=/\.json$/i.test(f.name);originalFile=await f.text();
  $('source').value=isJSON?'':originalFile;$('name').value=f.name.replace(/\.[^.]+$/,'');preview()
 }
}
function handoff(){
 const out=[db.name+' · 改稿交接 V'+db.version,'', '改动及关联'];
 db.history.forEach(h=>{
  out.push(label(h.line)+(h.undone?' 已撤销':''),h.old+' → '+h.value);
  if(!h.undone)for(const r of h.refs)out.push(label(r.line)+' · '+r.kind+' · '+(db.lines[r.line]===r.source?r.decision||'待复核':'来源已变')+' · '+r.source)
 });
 out.push('','文字分镜');
 db.shots.forEach((s,i)=>out.push('SHOT '+num(i)+' · '+label(s.line)+' · '+s.text+(needsReview(s)?' · 需复审':'')));
 out.push('','场记');
 for(const [i,n] of Object.entries(db.notes))out.push(label(+i)+' · '+(note(+i)?n.type:'来源已变')+' · '+n.text);
 return out.join('\n')
}
function download(k){
 const blob=new Blob([{原稿:db.original,当前剧本:raw(),完整项目:JSON.stringify(db),交接表:handoff()}[k]],{type:'text/plain;charset=utf-8'});
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=db.name+'-'+k+(k==='完整项目'?'.json':'.txt');a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);$('modal').close()
}
const actions=['推荐下一步','场次整理','人物地点与道具','人物卡','事件顺序','谁知道什么','故事方向','分集大纲','续写一场','因果矛盾','伏笔与节奏','对白精修','单句改写','跨场影响','文字分镜','成稿审阅','原句保真检查','事实与推测','查找反证','修改回归检查'];
let task=13,request='';
function assistant(){
 return '<h2>编剧助手</h2><small>本机推理 · 仅生成候选稿，由你决定是否使用</small><select id="action">'+actions.map((v,i)=>'<option value="'+i+'" '+(task===i?'selected':'')+'>S'+String(i).padStart(2,'0')+'　'+v+'</option>').join('')+'</select><textarea id="ask" placeholder="补充创作意图、反证或限制条件">'+esc(request)+'</textarea><div class="row">'+button('generate',busy?'正在生成…':'生成建议','','primary')+button('prompt','查看指令')+'</div><hr>'+db.drafts.map(d=>'<div class="card"><small>'+esc(d.title)+'</small><pre>'+esc(d.text)+'</pre></div>').join('')
}
function promptText(){
 const s=scenes[scene];
 return ['任务：'+actions[task],request,'选中句：'+db.lines[line],'当前场：'+db.lines.slice(s.start,s.end).join('\n').slice(0,950),'相关行（节选）：'+impact(term).slice(0,8).map(r=>label(r.line)+' '+r.kind+' '+r.source.slice(0,100)).join('\n'),'已知信息：'+Object.entries(db.notes).filter(([i])=>note(+i)).map(([i,v])=>label(+i)+v.type+v.text).join('\n').slice(0,320),'大纲：'+db.outline.slice(0,250),'最近变更：'+JSON.stringify(current()||{}).slice(0,280),'只针对所给节选，不推断未提供的内容。'].join('\n')
}
async function generate(){
 if(busy)return;
 const doc=db, title=actions[task]+' · '+label(line)+' · V'+db.version, prompt=promptText();
 busy=true;render();
 try{
  const res=await fetch('/assist',{method:'POST',headers:{'X-Desk':'local'},body:prompt});
  const text=await res.text();
  if(!res.ok)throw Error(text);
  if(doc===db){db.drafts.unshift({title,text});save()}
 }catch(e){notify(location.protocol==='file:'?'请从启动场记.command 打开本机助手':e.message)}
 finally{busy=false;render()}
}
function bind(){
 let links=db.links.filter(l=>l.from===line);
 popup('绑定下游引用 · L'+(line+1),'<p>标记依赖这一行的后文。即使改名或没有共同关键词，仍会沿引用链追踪。</p><input id="dest" type="number" min="1" placeholder="输入下游原句行号，例如 9"><div id="target"></div>'+links.map(l=>button('unlink','解除 L'+(l.to+1)+' · '+db.lines[l.to],l.to,'item')).join(''),'绑定引用',()=>{
  const to=Number($('dest').value)-1;
  if(!db.lines[to]?.trim()||to===line||links.some(l=>l.to===to)){
   $('target').textContent='请选择另一条未绑定的有效行';return
  }
  db.links.push({from:line,to});$('modal').close();save();render()
 });
 $('dest').oninput=()=>{$('target').textContent=db.lines[Number($('dest').value)-1]||'没有对应正文'}
}
const ops={
 bind,unlink:i=>{db.links=db.links.filter(l=>l.from!==line||l.to!==+i);$('modal').close();save();render()},
 close:()=>$('modal').close(),mode:v=>{mode=v;render(true)},jump:i=>jump(+i,true),line:i=>{line=+i;term=infer(db.lines[line]);document.querySelectorAll('.line').forEach(b=>b.classList.toggle('selected',b.id==='l'+line));side();if(heading(db.lines[line]))edit()},
 person:n=>{term=n;side()},edit,
 note:()=>field('场记 · L'+(line+1),db.notes[line]?.text||'',v=>{db.notes[line]={type:$('type').value,text:v,source:db.lines[line]}},'<select id="type">'+['事实','角色自述','悬念','推测','伏笔','已回收'].map(t=>'<option '+(note(line)?.type===t?'selected':'')+'>'+t+'</option>').join('')+'</select>'+button('unmark','移除标注','','mini')),
 unmark:()=>{delete db.notes[line];$('modal').close();save();render()},
 shot:()=>field('新增文字分镜','',v=>db.shots.push({line,text:v,source:db.lines[line],checked:db.version})),
 changeShot:i=>field('核实镜头并绑定当前原句',db.shots[i].text,v=>{let x=db.shots[i];x.text=v;x.source=db.lines[x.line];x.checked=db.version},'<p>'+esc(db.lines[db.shots[i].line])+'</p>'),
 removeShot:i=>{if(confirm('确定移除这个镜头？')){db.shots.splice(i,1);save();render()}},
 outline:()=>{db.outline=$('outline').value;save();notify('大纲已保存')},
 review:a=>popup('本次改动 · 只处理此引用',['需要返工','保留悬念','无需修改','已核对',''].map(v=>button('decide',v||'重新打开',a+','+v,'item')).join('')),
 decide:a=>{const [i,j,v]=a.split(',');db.history[i].refs[j].decision=v;$('modal').close();save();render()},
 original:()=>popup('原稿 · 只读','<pre>'+esc(db.original)+'</pre>'),
 append:()=>field('在本场末尾追加','',v=>insert(scenes[scene].end,v)),
 download,generate,prompt:()=>popup('本机任务 · 可复制到编剧对话','<pre>'+esc(promptText())+'</pre>')
};
document.addEventListener('click',e=>{let b=e.target.closest('[data-op]');if(b)ops[b.dataset.op](b.dataset.arg)});
document.addEventListener('input',e=>{if(e.target.id==='outline'){db.outline=e.target.value;save()}if(e.target.id==='action')task=+e.target.value;if(e.target.id==='ask')request=e.target.value});
$('paper').ondblclick=e=>{if(e.target.closest('.line'))edit()};
$('undo').onclick=()=>{
 let h=current();if(!h||h.value!==db.lines[h.line])return notify('已变化，不能安全撤销');
 db.lines[h.line]=h.old;h.undone=true;db.version++;save();jump(h.line);notify('已撤销单句改动')
};
$('undo').title='撤销最近一次单句改稿';
$('search').oninput=list;
$('title').onclick=()=>field('作品名称',db.name,v=>db.name=v);
$('imports').onclick=importDesk;
$('demo').onclick=()=>replace(example());
$('addScene').onclick=()=>field('添加场次','第'+(scenes.length+1)+'场　',v=>insert(db.lines.length,v));
$('export').onclick=()=>popup('导出',['完整项目','当前剧本','交接表','原稿'].map(k=>button('download',k+(k==='完整项目'?' · JSON':' · TXT'),k,'item')).join(''));
render()
