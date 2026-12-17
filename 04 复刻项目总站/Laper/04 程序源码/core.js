const Core = (() => {
  const header = /^(?:第[零〇一二两三四五六七八九十百千\d]+场|场景\s*\d+|\d+[-－.]\d+(?=\s)|(?:INT\.?\/EXT|INT|EXT|I\/E)\.(?=\s|$)|[内外][.．景/](?:外景?)?)/i
  const episode = /^第[零〇一二两三四五六七八九十百千\d]+集/
  const speech = /^([^：:\n]{1,16})[：:](.*)$/
  const norm = s => s.replace(/\r\n?/g, '\n')
  function parse(text) {
    const lines = norm(text).split('\n')
    const scenes = [], people = new Map()
    let ep = '', current
    lines.forEach((raw, i) => {
      const value = raw.trim()
      if (episode.test(value)) ep = value.match(episode)[0]
      const head = header.test(value.replace(episode, '').trim())
      if (!current || (current.head && (head || episode.test(value)))) {
        current = {title: head ? value : (episode.test(value) ? value : '未分场'), ep,
          start: i, head, index: scenes.length, lines: []}
        scenes.push(current)
      }
      if (head) Object.assign(current, {head:true, title:value, ep})
      const dialog = !head && !episode.test(value) && value.match(speech)
      const name = dialog ? dialog[1].trim() : ''
      if (name) {
        if (!people.has(name)) people.set(name, new Set())
        people.get(name).add(current.index)
      }
      current.lines.push({i, raw, name, words: name ? dialog[2] : raw, head, scene: current.index})
    })
    for (const s of scenes) {
      s.body = s.lines.map(l => l.raw).join('\n')
      s.summary = s.lines.find(l => !l.head && l.raw.trim() && !episode.test(l.raw))?.raw || '尚未写入内容'
    }
    return {scenes, people, lines: scenes.flatMap(s => s.lines)}
  }
  function replaceLine(text, index, expected, next) {
    const lines = text.split('\n')
    if (lines[index] !== expected || /[\r\n]/.test(next)) throw Error('原句已变化或新句含换行，请重新选择。')
    lines[index] = next
    return lines.join('\n')
  }
  function project(title, text) {
    const script = norm(text)
    return {version: 1, title, text: script, original: script, notes: '', cards: {}, shots: [], sources: [],
      marks: [], past: [], future: [], draft: '', instruction: ''}
  }
  function restore(raw) {
    const p = JSON.parse(raw)
    const strings = (o, keys) => o && keys.every(k => typeof o[k] === 'string')
    if (p?.version !== 1 || !strings(p,['title','text','original','notes','draft','instruction']) ||
      !p.title.trim() || !p.cards || Array.isArray(p.cards) || typeof p.cards !== 'object' ||
      !Object.values(p.cards).every(x => typeof x === 'string') ||
      !['past','future','marks'].every(k => Array.isArray(p[k]) && p[k].every(x => typeof x === 'string')) ||
      !Array.isArray(p.sources) || !p.sources.every(x=>typeof x==='string') ||
      !Array.isArray(p.shots) || !p.shots.every(s => strings(s,['title','size','desc']) &&
        Number.isInteger(s.source) && typeof p.sources[s.source]==='string' &&
        Number.isSafeInteger(s.scene) && s.scene >= 0)) throw Error('项目备份格式不正确')
    return p
  }
  function fdx(text) {
    const xml = s => s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    const para = (type,s) => `<Paragraph Type="${type}"><Text>${xml(s)}</Text></Paragraph>`
    const body = parse(text).lines.map(l => l.name ? para('Character',l.name)+para('Dialogue',l.words)
      : para(l.head ? 'Scene Heading' : 'Action',l.raw)).join('\n')
    return `<?xml version="1.0" encoding="UTF-8"?>\n<FinalDraft DocumentType="Script" Template="No" Version="1"><Content>${body}</Content></FinalDraft>`
  }
  function csv(rows) {
    const cell = v => '"' + String(v).replace(/^[\s]*[=+\-@]/,m=>"'"+m).replace(/"/g,'""') + '"'
    return '\uFEFF'+rows.map(r => r.map(cell).join(',')).join('\r\n')
  }
  return {parse,replaceLine,project,restore,fdx,csv,norm}
})()
if (typeof module !== 'undefined') module.exports = Core
