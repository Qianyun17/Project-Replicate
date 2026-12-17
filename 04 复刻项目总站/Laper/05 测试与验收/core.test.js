const {test}=require('node:test')
const assert=require('node:assert/strict')
const {parse,replaceLine,project,restore,fdx,csv}=require('../04 程序源码/core.js')
test('同句按行号改动并保留空行',()=>{
  const text='甲：是。\n\n甲：是。\n'
  assert.equal(replaceLine(text,2,'甲：是。','甲：不。'),'甲：是。\n\n甲：不。\n')
  assert.throws(()=>replaceLine(text,0,'乙：是。','甲：不。'))
  assert.throws(()=>replaceLine(text,2,'甲：是。','第一句\n第二句'))
})
test('中英场头和集标题，保留全稿',()=>{
  const text='第一集\n第1场 庭院\n青：走\n第二集\nEXT. SEA - DAY\n青：好'
  const data=parse(text)
  assert.equal(data.scenes.length,2)
  assert.equal(data.lines.map(l=>l.raw).join('\n'),text)
  assert.equal(data.people.get('青').size,2)
  assert.equal(parse('序言').scenes[0].title,'未分场')
})
test('完全空白行和前言不被识别成额外场次',()=>{
  assert.equal(parse('\n\n第1场 房间\n\n第2场 楼梯').scenes.length,2)
  assert.equal(parse('故事梗概\n第1场 房间').scenes.length,1)
})
test('项目备份完整回读，损坏嵌套项拒收',()=>{
  const p=project('雨天','甲：好\r\n')
  assert.deepEqual(restore(JSON.stringify(p)),p)
  p.shots=[null]
  assert.throws(()=>restore(JSON.stringify(p)))
  assert.throws(()=>restore('{}'))
})
test('XML 转义和 CSV 单元格',()=>{
  assert.match(fdx('林：A&B<1>'),/A&amp;B&lt;1&gt;/)
  assert.equal(csv([['=2+2','a,"b"']]),'\uFEFF"\'=2+2","a,""b"""')
})
