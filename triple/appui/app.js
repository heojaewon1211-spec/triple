'use strict'
const $ = (q) => document.querySelector(q)
const api = () => window.pywebview.api
let open = null      // the chat on the screen
let busy = null      // the chat Triple works on
let answer = null    // where its words go now
let words = null     // the piece of text being written
let written = ''

const SVG = 'http://www.w3.org/2000/svg'
function icon (id) {
  const s = document.createElementNS(SVG, 'svg'), u = document.createElementNS(SVG, 'use')
  u.setAttribute('href', '#' + id); s.append(u); return s
}
function el (tag, props, ...kids) {
  const e = Object.assign(document.createElement(tag), props || {}); e.append(...kids); return e
}
let noteTimer
function note (text) {
  $('#note').textContent = text; $('#note').classList.add('on')
  clearTimeout(noteTimer); noteTimer = setTimeout(() => $('#note').classList.remove('on'), 5000)
}
async function call (name, ...args) {
  try { return await api()[name](...args) } catch (e) { note(String(e.message || e)); throw e }
}
const safely = (fn) => (...a) => { Promise.resolve(fn(...a)).catch(() => {}) } // call() said it already

// Claude's words: a little Markdown, always put in as text and never as HTML ------------------------------
function inline (text, into) {
  for (const part of text.split(/(`[^`]+`|\*\*[^*]+\*\*)/)) {
    if (/^`[^`]+`$/.test(part)) into.append(el('code', { textContent: part.slice(1, -1) }))
    else if (/^\*\*[^*]+\*\*$/.test(part)) into.append(el('b', { textContent: part.slice(2, -2) }))
    else if (part) into.append(part)
  }
  return into
}
function markdown (text) {
  const out = []; let list = null, para = null, code = null
  for (const line of text.split('\n')) {
    if (/^\s*```/.test(line)) {
      if (code) code = null
      else { code = el('code'); out.push(el('pre', null, code)); list = para = null }
      continue
    }
    if (code) { code.append(line + '\n'); continue }
    const item = /^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/.exec(line), head = /^#{1,6}\s+(.*)$/.exec(line)
    if (item) {
      const kind = item[1] ? 'ol' : 'ul'
      if (!list || list.localName !== kind) { list = el(kind); if (item[1]) list.start = Number(item[1]); out.push(list) }
      list.append(inline(item[2], el('li'))); para = null
    } else if (head) { out.push(inline(head[1], el('h2'))); list = para = null }
    else if (!line.trim()) { list = para = null }
    else {
      if (para) para.append(el('br')); else { para = el('div'); out.push(para) }
      inline(line, para); list = null
    }
  }
  return out
}

// the talk ------------------------------------------------------------------------------------------------
const talk = $('#talk')
function follow (fn) { // stay at the end unless the user scrolled up
  const at = talk.scrollHeight - talk.scrollTop - talk.clientHeight < 60
  fn(); if (at) talk.scrollTop = talk.scrollHeight
}
function finishStep () { talk.querySelectorAll('.step i').forEach((i) => i.replaceWith(icon('ok'))) }
function addStep (label, running) {
  words = null; finishStep()
  answer.append(el('div', { className: 'step' }, running ? el('i') : icon('ok'), label))
}
function addText (text) {
  if (!words) { words = el('div'); written = ''; finishStep(); answer.append(words) }
  written += text; words.replaceChildren(...markdown(written))
}
function keepButton () { // the same words the next time: done at once, without Claude
  const b = el('button', { className: 'btn keep', textContent: '다음부터 바로 하기', title: '같은 말을 하면 Claude를 기다리지 않고 바로 해요' })
  b.onclick = safely(async () => {
    const k = await call('keep_task'); b.remove(); mine()
    note(k.words.length ? `기억했어요. "${k.words[0]}" 자리에 다른 말을 넣어도 바로 할게요.` : '기억했어요. 같은 말을 하면 바로 할게요.')
  })
  return b
}
function mendButton (m) {
  const b = el('button', { className: 'btn keep', textContent: `다음부터 "${m.new}" 누르기`, title: `"${m.old}" 버튼이 없어져서 Claude가 두 번 이렇게 했어요` })
  b.onclick = safely(async () => { await call('mend_task'); b.remove(); note(`"${m.name}"을(를) 고쳤어요. 다음부터 바로 할게요.`) })
  return b
}
function goOnButton () { // what was done stays; Claude looks at the screen first
  const b = el('button', { className: 'btn', textContent: '이어서 하기', title: '화면을 먼저 보고 남은 것만 해요' })
  b.onclick = safely(async () => { b.disabled = true; try { await call('go_on') } finally { b.disabled = false } })
  return el('div', { className: 'btns after' }, b)
}
function reallyButton () { // it was only the preview: the press switches to 실제 조작 and does the task
  const b = el('button', { className: 'btn main', textContent: '실제로 하기', title: '실제 조작으로 바꾸고, 방금 한 말을 정말로 해요' })
  b.onclick = safely(async () => { b.disabled = true; try { await call('really'); mode(true) } finally { b.disabled = false } })
  return el('div', { className: 'btns after' }, el('p', { textContent: '미리보기라서 실제로는 아무것도 하지 않았어요.' }), b)
}
function undoButton () {
  const b = el('button', { className: 'btn keep', textContent: '되돌리기' })
  b.onclick = safely(async () => { b.disabled = true; try { const said = await call('undo_task'); if (said) note(said) } finally { b.remove() } })
  return b
}
function newAnswer () { answer = el('div', { className: 'triple' }); words = null; talk.append(answer) }
function addMe (text, pictures, quoted, spoken, files) {
  const e = el('div', { className: 'me', textContent: text })
  if (pictures) e.prepend(el('small', { textContent: `사진 ${pictures}장` }))
  if (files && files.length) e.prepend(el('small', { textContent: files.slice(0, 5).join(', ') + (files.length > 5 ? ` 외 ${files.length - 5}개` : '') }))
  if (quoted) e.prepend(el('small', { className: 'quoted', textContent: quoted }))
  if (spoken) e.append(wrongButton(e, text))
  talk.append(e)
}
function wrongButton (e, heard) { // said by voice and written wrongly: put right once, right the next time
  const b = el('button', { className: 'wrong', type: 'button', textContent: '잘못 들었어요' })
  b.onclick = () => {
    const box = el('input', { value: heard }); box.setAttribute('aria-label', '맞는 말')
    const form = el('form', { className: 'form' }, box, el('button', { className: 'btn main', textContent: '고쳐서 하기' }))
    form.onsubmit = (ev) => { ev.preventDefault(); safely(async () => {
      const learned = await call('heard_wrong', heard, box.value); form.remove()
      if (learned.length) note(`기억했어요. "${learned[0].heard}"(이)라고 들리면 "${learned[0].means}"(으)로 알아들을게요.`)
    })() }
    b.replaceWith(form); box.focus()
  }
  return b
}
function show (chat) {
  page(null); open = chat ? chat.id : null
  talk.replaceChildren(); answer = words = null
  for (const m of chat ? chat.messages : []) {
    if (m.role === 'user') { addMe(m.text, m.pictures, m.quote, m.spoken, m.files); continue }
    newAnswer()
    for (const p of m.parts) p.step ? addStep(p.step, false) : (words = null, addText(p.text || ''))
    if (m.problem) answer.append(el('div', { className: 'problem', textContent: m.problem }))
  }
  if (chat && busy !== chat.id && answer && (chat.messages.at(-1) || {}).trouble) answer.append(goOnButton())
  document.body.classList.toggle('empty', !chat)
  if (chat && busy === open && !answer) newAnswer()
  talk.scrollTop = talk.scrollHeight
  mark(); buttons()
  $('#text').focus(); readied = 0
}
function mark () { document.querySelectorAll('.past').forEach((p) => p.classList.toggle('on', p.dataset.id === open && $('#page').hidden)) }
const find = $('#find')
let looking = 0
async function search () { // the last thing typed counts, also when an earlier answer comes later
  const n = ++looking, found = find.value.trim() ? await call('find_chats', find.value) : await call('chats')
  if (n === looking) past(found, true)
}
find.oninput = () => { clearTimeout(find.soon); find.soon = setTimeout(safely(search), 150) }
function past (chats, searched) {
  if (!searched && find.value.trim()) return safely(search)()
  $('#past-label').hidden = find.hidden = !chats.length && !find.value.trim()
  if (!chats.length && find.value.trim()) return $('#past').replaceChildren(el('p', { className: 'none', textContent: '찾는 말이 있는 대화가 없어요.' }))
  $('#past').replaceChildren(...chats.map((c) => {
    const go = el('button', { className: 'item', title: c.title }, el('span', { textContent: c.title }, ...(c.found ? [el('small', { textContent: c.found })] : [])))
    go.onclick = safely(async () => show(await call('open_chat', c.id)))
    const del = el('button', { className: 'del', title: '대화 지우기' }, icon('x')); del.setAttribute('aria-label', '대화 지우기')
    del.onclick = safely(async () => {
      if (!confirm(`"${c.title}" 대화를 지울까요?`)) return
      past(await call('delete_chat', c.id)); if (open === c.id) show(null)
    })
    const row = el('div', { className: 'past' }, go, del); row.dataset.id = c.id; return row
  }))
  mark()
}

// asking ----------------------------------------------------------------------------------------------------
const text = $('#text')
function buttons () {
  const none = !text.value.trim() && !shots.length && !files.length, stop = busy && none, go = $('#b-go')
  go.querySelector('use').setAttribute('href', stop ? '#stop' : '#up')
  go.title = stop ? '멈추기' : '보내기'; go.setAttribute('aria-label', go.title)
  go.disabled = !busy && none
  text.style.height = 'auto'; text.style.height = Math.min(text.scrollHeight, 200) + 'px'
  text.placeholder = open ? '이어서 할 일 적기' : '컴퓨터로 할 일을 적거나 말해 주세요'
  $('#mode').disabled = $('#model').disabled = !!busy
}
// pictures: pasted, dropped or picked; made small here, sent with the next message
let shots = [], named = []
function paintShots () {
  $('#shots').hidden = !shots.length
  $('#shots').replaceChildren(...shots.map((url, i) => {
    const b = el('button', { type: 'button', title: '사진 빼기' }, el('img', { src: url, alt: '' }), icon('x'))
    b.setAttribute('aria-label', '사진 빼기'); b.onclick = () => { shots.splice(i, 1); named.splice(i, 1); paintShots() }
    return b
  }))
  buttons()
}
// other files put into the window: Triple's other side knows where they are, this page only their names and numbers
let files = [], early = [], unheard = 0
function paintFiles () {
  $('#files').hidden = !files.length
  $('#files').replaceChildren(...files.map((f, i) => {
    const b = el('button', { type: 'button', title: '빼기' }, el('span', { textContent: (f.folder ? '폴더 ' : '') + f.name }), icon('x'))
    b.setAttribute('aria-label', `${f.name} 빼기`); b.onclick = () => { files.splice(i, 1); paintFiles() }
    return b
  }))
  buttons()
}
function addFiles (e) {
  clearTimeout(unheard)
  for (const f of e.files) {
    if (f.picture) { // it is shown as a picture already, or is about to be
      const shot = named.find((n) => n.dropped && !n.id && n.name === f.name)
      shot ? shot.id = f.id : early.push(f)
    }
    else if (files.length < 20 && !files.some((o) => o.name === f.name && o.id === f.id)) files.push(f)
  }
  if (e.said.length) note(e.said.slice(0, 3).join('\n') + (e.said.length > 3 ? `\n… ${e.said.length - 3}개 더` : ''))
  if (e.files.length) ready()
  paintFiles()
}
const isPicture = (f) => f.type.startsWith('image/')
async function addPictures (given, dropped = false) {
  for (const f of [...given].filter(isPicture)) {
    if (shots.length >= 4) { note('사진은 한 번에 4장까지예요.'); break }
    let bmp
    try { bmp = await createImageBitmap(f) } catch (e) { note('열 수 없는 사진이에요.'); continue }
    const s = Math.min(1, 1568 / Math.max(bmp.width, bmp.height))
    const c = el('canvas', { width: Math.max(1, Math.round(bmp.width * s)), height: Math.max(1, Math.round(bmp.height * s)) })
    const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(bmp, 0, 0, c.width, c.height)
    shots.push(c.toDataURL('image/jpeg', 0.88)); 
    const known = dropped ? early.findIndex((o) => o.name === f.name) : -1
    named.push({ name: f.name, dropped, id: known < 0 ? '' : early.splice(known, 1)[0].id }); ready()
  }
  paintShots()
}
document.addEventListener('paste', (e) => { 
  const given = [...e.clipboardData.files]
  if (!given.length) return
  e.preventDefault(); safely(addPictures)(given)
  if (!given.every(isPicture)) note('붙여넣은 파일은 어디 있는지 알 수 없어요. 이 창에 끌어다 놓아 주세요.')
})
document.addEventListener('dragover', (e) => e.preventDefault())
document.addEventListener('drop', (e) => {
  e.preventDefault()
  const given = [...e.dataTransfer.files]
  clearTimeout(unheard); early = []
  if (!given.every(isPicture)) unheard = setTimeout(() => note('놓은 파일이 어디 있는지 알 수 없었어요. 파일 이름이나 폴더를 적어 주세요.'), 4000)
  safely(addPictures)(given, true)
})
$('#b-add').onclick = () => $('#file').click()
$('#file').onchange = (e) => { safely(addPictures)([...e.target.files]); e.target.value = '' }

let quote = '' // the text marked in the program before, brought by the shortcut
function setQuote (q) {
  quote = q || ''; $('#quote').hidden = !quote
  $('#quote span').textContent = quote; buttons()
}
$('#quote button').onclick = () => { setQuote(''); text.focus() }

async function send (what) {
  if (!what.trim() && files.length) what = files.every((f) => f.folder) ? '이 폴더를 봐줘.' : '이 파일을 봐줘.'
  if (!what.trim() && shots.length) what = '이 사진을 봐줘.'
  if (!what.trim()) return
  const sent = shots, names = named, along = files, marked = quote; shots = []; named = []; files = []; setQuote('')
  text.value = ''; paintShots(); paintFiles()
  try {
    const r = await call('send', what, false, sent, marked, '', [...along.map((f) => f.id), ...names.map((n) => n.id).filter(Boolean)])
    if (r.waiting) note('지금 하는 일이 끝나면 이어서 할게요.')
  } catch (e) { text.value = what; shots = sent; named = names; files = along; setQuote(marked); paintShots(); paintFiles() }
}
$('#ask').onsubmit = (e) => { e.preventDefault(); safely(() => busy && !text.value.trim() && !shots.length && !files.length ? call('stop') : send(text.value))() }
let readied = 0
function ready () { // Claude starts while the user still writes; asked for at most every ten seconds
  if (busy || Date.now() - readied < 10000) return
  readied = Date.now(); api().get_ready().catch(() => {})
}
text.oninput = () => { if (text.value.trim()) ready(); buttons() }
text.onkeydown = (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); safely(send)(text.value) }
}
const examples = [...document.querySelectorAll('#ideas button')]
examples.forEach((b) => { b.onclick = () => safely(send)(b.textContent) })
const startOf = (s) => s.said || `배운 일 "${s.name}" 해줘`
function start (s) { // a task with a blank: the word that may be another one is marked, ready to be written over
  if (!s.words.length || !s.said) return send(startOf(s))
  text.value = s.said; buttons(); text.focus()
  const at = s.said.indexOf(s.words[0]); text.setSelectionRange(at, at + s.words[0].length)
}
async function mine () { // the user's own tasks in place of the examples, the newest first
  const own = (await call('skills')).slice(-6).reverse()
  $('#ideas').replaceChildren(...(own.length ? own.map((s) => el('button', { textContent: s.name, title: s.name, onclick: () => safely(start)(s) })) : examples))
}
$('#b-new').onclick = safely(async () => { await call('new_chat'); show(null) })
$('#b-big').onclick = safely(() => call('expand'))
let hearing = false
$('#b-mic').onclick = safely(() => (hearing || ready(), call(hearing ? 'talk_off' : 'talk')))

// the live talk -------------------------------------------------------------------------------------------------
const live = { on: false, state: 'starting', acting: false, speaking: false, muted: false, last: '' }
const LIVE = { starting: '마이크를 준비하고 있어요', ready: '말해 주세요', hearing: '듣고 있어요', thinking: '생각하고 있어요', working: '일하고 있어요', speaking: '말하고 있어요', muted: '마이크를 껐어요' }
function paintLive () {
  $('#live').hidden = !live.on
  if (!live.on) { delete document.body.dataset.live; return }
  const s = live.muted ? 'muted' : live.state === 'listening' ? 'hearing' : live.acting ? 'working' : live.speaking ? 'speaking'
    : live.state === 'starting' ? 'starting' : busy || live.state === 'transcribing' ? 'thinking' : 'ready'
  if (document.body.dataset.live !== s) { document.body.dataset.live = s; $('#live-state').textContent = LIVE[s] }
  const go = $('#b-mute'); go.title = live.muted ? '마이크 켜기' : '마이크 끄기'; go.setAttribute('aria-label', go.title)
  go.querySelector('use').setAttribute('href', live.muted ? '#nomic' : '#mic')
}
function liveAnswer (text) { // the last sentences, without marks
  live.last += text; $('#live-answer').textContent = live.last.replace(/[*_`#>]+/g, '').trim().slice(-220)
}
const setLive = (on) => call('live_talk', on)
$('#b-live').onclick = safely(async () => {
  Object.assign(live, { on: true, state: 'starting', acting: false, speaking: false, muted: false, last: '' })
  $('#live-said').textContent = $('#live-answer').textContent = ''; paintLive()
  ready()
  try { await setLive(true) } catch (e) { live.on = false; paintLive() }
})
$('#b-end').onclick = safely(() => setLive(false))
$('#b-mute').onclick = safely(async () => { live.muted = !live.muted; paintLive(); await call('live_pause', live.muted) })
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && live.on) safely(setLive)(false) })

$('#mode').onchange = safely(async (e) => {
  const live = e.target.value === 'live'
  if (live && !confirm('실제로 클릭하고 입력하게 할까요?\n언제든 Esc를 두 번 누르면 멈춰요.')) { e.target.value = 'dry'; return }
  try { mode(await call('set_mode', live)) } catch (err) { mode(!live) }
})
$('#model').onchange = safely((e) => call('set_model', e.target.value))
function mode (live) { $('#mode').value = live ? 'live' : 'dry'; document.body.classList.toggle('dry', !live) }

// what happens ------------------------------------------------------------------------------------------------
// what the assistant says by itself ------------------------------------------------------------------------------
const nudges = $('#nudges')
function card (inside, buttons, away) {
  const one = el('div', null, el('div', { className: 'said' }, el('div', null, ...inside),
    el('button', { type: 'button', title: '닫기', onclick: safely(async () => { gone(one); if (away) await away() }) }, icon('x'))),
  ...(buttons.length ? [el('div', { className: 'btns' }, ...buttons)] : []))
  return one
}
function gone (one) { one.remove(); nudges.hidden = !nudges.children.length }
function put (one) { nudges.prepend(one); while (nudges.children.length > 4) nudges.lastChild.remove(); nudges.hidden = false }
function nudge (n) {
  const one = card([el('p', { textContent: n.text })], [
    ...n.acts.map((label, i) => btn(label, async () => { gone(one); const said = await call('nudge_do', n.id, i); if (said) note(said) }, !i)),
    ...(n.asked ? [] : [el('button', { type: 'button', className: 'never', textContent: '이런 건 알리지 마', onclick: safely(async () => { gone(one); await call('nudge_no', n.id, true); note('네, 이런 것은 다시 알리지 않을게요. 비서에서 되돌릴 수 있어요.') }) })])
  ], () => call('nudge_no', n.id))
  return one
}
function offer (care) { // once: it looks at nothing before the user says so
  if (care.asked || care.on) return
  const one = card([el('b', { textContent: '제가 먼저 챙겨 드릴까요?' }),
    el('p', { textContent: '답을 기다리는 글, 다가오는 약속, 끝난 다운로드, 멈춘 창을 살펴보고 필요할 때만 말할게요. 이 PC 안에서만 보고, 보내기와 삭제는 언제나 먼저 물어봐요.' })],
  [btn('켜기', async () => { gone(one); await call('set_care', 'on', true); note('이제 먼저 챙겨 드릴게요. 비서에서 고를 수 있어요.') }, true), btn('괜찮아요', async () => { gone(one); await call('set_care', 'asked', true) })],
  () => call('set_care', 'asked', true))
  put(one)
}
function newer (u) { // only the press puts it in
  const one = card([el('b', { textContent: `새 버전 ${u.version}이 나왔어요` }), el('p', { textContent: `지금은 ${u.now}이에요. 설정, 기억, 배운 일은 그대로 있어요. 설치하는 몇 분 동안 Triple이 닫혔다가 다시 열려요.` })],
    [btn('지금 설치', async (ev) => { const b = ev?.currentTarget; if (b) b.disabled = true; try { note(await call('install_update')) } finally { if (b) b.disabled = false } }, true), btn('나중에', async () => { gone(one) })])
  put(one)
}
function called (me) { // it goes by the name the user gave it, everywhere in the window
  document.querySelectorAll('.brand span').forEach((b) => { b.textContent = me.called === '트리플' ? 'Triple' : me.called })
  $('#hello').textContent = me.hello
}

const on = {
  nudge (e) { for (const n of e.rows) put(nudge(n)); if (e.first) put(card([el('b', { textContent: e.first })], [])) },
  files (e) { addFiles(e) },
  briefing (e) { put(card(markdown(e.text), [])) },
  me (e) { called(e) },
  open (e) { show(e.chat) },
  began (e) {
    document.querySelectorAll('.after').forEach((b) => b.remove())
    busy = e.chat; past(e.chats)
    if (e.here && !$('#page').hidden) page(null)
    if (e.here && open !== e.chat) { talk.replaceChildren(); open = e.chat }
    if (open === e.chat) {
      document.body.classList.remove('empty'); addMe(e.text, e.pictures, e.quote, e.spoken, e.files); newAnswer(); talk.scrollTop = talk.scrollHeight
    }
    live.last = ''; $('#live-said').textContent = e.text; $('#live-answer').textContent = ''; paintLive()
    mark(); buttons()
  },
  crew (e) { crew(e.all) },
  helper (e) { if (e.chat === open) follow(() => { if (e.undo) document.querySelectorAll('.after').forEach((b) => b.remove()); talk.append(el('div', { className: 'triple' }, ...markdown(e.text), ...(e.undo ? [el('div', { className: 'btns after' }, undoButton())] : []))) }) },
  live (e) { live.on = e.on; paintLive() },
  words (e) { $('#live-said').textContent = e.text },
  early (e) { $('#live-answer').textContent = e.text },
  tested (e) { mic.got(e) },
  level (e) { mic.level(e.value); $('#orb').style.setProperty('--loud', live.muted ? 0 : e.value) },
  speaking (e) { live.speaking = e.on; paintLive() },
  acting () { live.acting = true; paintLive() },
  text (e) { if (e.chat === busy) liveAnswer(e.text); if (e.chat === open && answer) follow(() => addText(e.text)) },
  aside (e) { if (e.chat === open && answer) follow(() => answer.append(el('div', { className: 'aside' }, el('b', { textContent: e.asked }), el('span', { textContent: e.text })))); liveAnswer(e.text) },
  step (e) { if (e.chat === open && answer) follow(() => addStep(e.text, true)) },
  ended (e) {
    busy = null; live.acting = false; paintLive()
    if (e.problem) liveAnswer(e.problem)
    if (e.chat === open && answer) {
      follow(() => {
        finishStep(); if (e.problem) answer.append(el('div', { className: 'problem', textContent: e.problem }))
        if (e.trouble) answer.append(goOnButton())
        if (e.drawn) answer.append(reallyButton())
        if (e.keep || e.undo || e.mend) answer.append(el('div', { className: 'btns after' }, ...(e.mend ? [mendButton(e.mend)] : []), ...(e.keep ? [keepButton()] : []), ...(e.undo ? [undoButton()] : [])))
      })
    }
    if (e.trouble === 'login') safely(setup)()
    buttons()
  },
  note (e) { note(e.text) },
  update (e) { newer(e) },
  new () { show(null); safely(() => call('new_chat'))() },
  write (e) { page(null); if (live.on) return; if (e.quote) setQuote(e.quote); text.focus() },
  small () { talk.scrollTop = talk.scrollHeight },
  voice (e) {
    if (e.state !== 'starting' || live.state === 'starting') live.state = e.state
    paintLive()
    hearing = e.state === 'listening'
    $('#b-mic').classList.toggle('hearing', hearing)
    $('#b-mic').classList.toggle('waiting', e.state === 'starting' || e.state === 'transcribing')
    if (e.state === 'starting' && !live.on) note('마이크를 준비하고 있어요. 처음에는 조금 걸려요.')
  }
}
async function events () {
  for (;;) {
    let list
    try { list = await api().next_events() } catch (e) { await new Promise((r) => setTimeout(r, 500)); continue }
    for (const e of list) { try { on[e.type] && on[e.type](e) } catch (err) { console.error(err) } }
  }
}

// the other pages -----------------------------------------------------------------------------------------------
function page (name) {
  if (mic.list) { mic.bar = mic.list = null; safely(() => call('mic_test', 'stop'))() }
  $('#page').hidden = !name; $('#chat').hidden = !!name
  document.querySelectorAll('[data-page]').forEach((b) => b.classList.toggle('on', b.dataset.page === name))
  mark()
}
document.querySelectorAll('[data-page]').forEach((b) => {
  b.onclick = safely(async () => { await pages[b.dataset.page](); page(b.dataset.page) })
})
function row (title, about, ...right) { return el('div', { className: 'row' }, el('div', null, title, el('small', { textContent: about })), ...right) }
function btn (label, fn, main) { return el('button', { className: 'btn' + (main ? ' main' : ''), textContent: label, type: 'button', onclick: safely(fn) }) }

const KINDS = { 바로: 'Triple이 바로 한 일', Claude: 'Claude가 한 일', 대화: '대화만' }
function speedTable (rows) {
  const line = (tag, ...cells) => el('tr', null, ...cells.map((c) => el(tag, { textContent: c })))
  const s = (n) => n === null ? '-' : `${n}초`
  return el('table', { className: 'speed' }, line('th', '', '버전', '첫 동작', '전체', '도구', '횟수'),
    ...rows.map((r) => line('td', KINDS[r.kind], r.version, s(r.first), s(r.all), `${r.calls}번`, r.times)))
}

// 내 마이크 시험 -------------------------------------------------------------------------------------------------
const mic = {
  bar: null, said: null, list: null,
  level (v) { if (this.bar) this.bar.style.width = `${Math.min(100, v * 400)}%` },
  got (e) {
    if (!this.list) return
    this.list.prepend(row(e.want, e.right ? '맞게 들었어요' : `이렇게 들었어요: ${e.got}`, el('span', { textContent: `${e.seconds}초` })))
    e.result ? this.over(e.result) : this.ask(e.wanted, e.at)
  },
  ask (wanted, at) { this.said.textContent = wanted; this.count.textContent = `${at + 1} / 20` },
  over (r) {
    this.bar = null
    this.box.replaceChildren(el('h2', { textContent: `20문장 중 ${r.right}개를 맞게 들었어요` }),
      el('p', { textContent: `글자는 ${r.letters}% 맞았고, 말이 끝나고 글이 되기까지 보통 ${r.seconds}초 걸렸어요.` }),
      el('div', { className: 'btns' }, ...(r.teach ? [btn(`틀린 말 ${r.teach}개 배우기`, async () => { await call('mic_learn'); await call('mic_test', 'stop'); await pages.settings(); note('기억했어요. 다음부터는 맞게 들을게요.') }, true)] : []),
        btn('다시 하기', () => this.open()), btn('끝내기', () => this.close())))
  },
  async open () {
    const s = await call('mic_test', 'start')
    this.said = el('p', { className: 'read' }); this.count = el('small'); this.list = el('div')
    this.bar = el('i'); this.box = el('div', { className: 'mictest' }, this.count, this.said, el('div', { className: 'loud' }, this.bar),
      el('div', { className: 'btns' }, btn('방금 것 다시', async () => { const s = await call('mic_test', 'again'); if (this.list.firstChild) this.list.firstChild.remove(); this.ask(s.wanted, s.at) }),
        btn('건너뛰기', async () => { const s = await call('mic_test', 'skip'); s.wanted ? this.ask(s.wanted, s.at) : this.close() }), btn('그만두기', () => this.close())))
    $('#page').replaceChildren(el('h1', { textContent: '내 마이크 시험' }),
      el('p', { textContent: '큰 글씨를 평소처럼 읽어 주세요. 읽은 말은 실행하지 않고, 녹음도 남기지 않아요.' }), this.box, this.list)
    this.ask(s.wanted, s.at)
  },
  async close () { this.bar = this.list = null; await call('mic_test', 'stop'); await pages.settings() }
}

const pages = {
  async assistant (data) {
    const [me, care, facts, did, set, deeds] = await Promise.all([call('me'), data || call('care'), call('facts'), call('did'), call('reminders'), call('deeds')])
    const again = async (next) => { const at = $('#page').scrollTop; await pages.assistant(next); $('#page').scrollTop = at }
    const field = (key, label, about, hint) => {
      const box = el('input', { value: me[key], placeholder: hint, maxLength: key === 'manner' ? 200 : 12 }); box.setAttribute('aria-label', label)
      box.onchange = safely(async () => { try { called(await call('set_me', key, box.value)); note('네, 그렇게 할게요.') } catch (e) { box.value = me[key] } })
      return row(label, about, box)
    }
    const tone = el('select', null, ...[['polite', '다정한 존댓말'], ['formal', '깍듯한 존댓말'], ['friend', '친구 같은 반말']].map(([v, t]) => el('option', { value: v, textContent: t })))
    tone.value = me.tone; tone.setAttribute('aria-label', '말투')
    tone.onchange = safely(async () => { await call('set_me', 'tone', tone.value); note('네, 그렇게 할게요.') })
    const flip = (key, label, about, is) => {
      const box = el('input', { type: 'checkbox', checked: is }); box.setAttribute('aria-label', label)
      box.onchange = safely(async () => again(await call('set_care', key, box.checked)))
      return row(label, about, box)
    }
    const from = el('input', { type: 'time', value: care.quiet[0] }), to = el('input', { type: 'time', value: care.quiet[1] })
    from.setAttribute('aria-label', '조용한 시간 시작'); to.setAttribute('aria-label', '조용한 시간 끝')
    from.onchange = to.onchange = safely(() => call('set_care', 'quiet', [from.value, to.value]))
    const most = el('select', null, ...[3, 5, 8, 12, 20].map((n) => el('option', { value: n, textContent: `${n}번` }))); most.value = care.a_day; most.setAttribute('aria-label', '하루에 많아야')
    most.onchange = safely(() => call('set_care', 'a_day', Number(most.value)))
    const more = el('input', { placeholder: '예: 보고서는 항상 PDF로 저장해' }); more.setAttribute('aria-label', '기억할 것')
    const add = el('form', { className: 'form' }, more, el('button', { className: 'btn', textContent: '기억하기' }))
    add.onsubmit = (e) => { e.preventDefault(); safely(async () => { await call('change_fact', 0, more.value); await again() })() }
    $('#page').replaceChildren(el('h1', { textContent: '비서' }),
      el('p', { textContent: '나만의 비서로 만들어 보세요. "네 이름은 이제 자비스야", "나를 대표님이라고 불러줘", "반말로 해줘"처럼 말로 해도 돼요.' }),
      field('name', '이름', '이 이름으로 불러도 대답해요', '트리플'), field('call', '나를 부르는 말', '', '예: 대표님'),
      row('말투', '', tone), field('manner', '성격', '어떤 비서면 좋을지 적어 주세요', '예: 짧고 재치 있게'),
      el('h2', { textContent: '먼저 챙기기' }),
      flip('on', '먼저 말 걸기', '이 PC 안에서만 살펴보고, 살펴볼 때는 Claude 한도를 쓰지 않아요', care.on),
      ...(care.on && care.blind ? [row('Windows가 알림을 보여주지 않아요', '열리는 설정에서 데스크톱 앱이 알림에 액세스하도록 허용해 주세요. 그래야 답을 기다리는 글을 알 수 있어요', btn('설정 열기', () => call('let_see'), true))] : []),
      ...(care.on ? [...care.about.flatMap((k) => [flip(k.key, k.label, k.about, k.on),
        ...(k.on && k.auto !== undefined ? [flip('auto ' + k.key, '↳ 알아서 하기', k.key === 'soon' ? '약속 전에 관련 파일을 미리 열어 둬요' : '묻지 않고 시작해요. 보내기, 결제, 삭제는 그래도 물어봐요', k.auto)] : []),
        ...(k.on && k.key === 'reply' ? [flip('drafts', '↳ 답장 준비해 두기', '받은 글을 Claude가 읽고 답장을 미리 써 둬요. 보내지는 않아요. 한도를 조금 써요', care.drafts)] : [])]),
        flip('briefing', '아침 브리핑', '그날 처음 PC를 쓸 때 오늘 할 일을 알려줘요', care.briefing),
        flip('aloud', '소리로도 알려주기', '화면 알림과 함께 말로도 해요', care.aloud),
        row('조용한 시간', '이때는 모아 뒀다가 나중에 알려줘요', from, to), row('하루에 많아야', '넘으면 아래 목록에만 남겨요', most)] : []),
      flip('phone', '폰으로도 알리기', '자리에 없으면 다 한 일과 허락이 필요한 일을, 예약한 일의 결과는 언제나 연결한 폰으로도 보내요', care.phone),
      flip('look_up', '일정과 메일 보기', '브리핑할 때 Claude에 연결한 캘린더와 메일을 읽기만 해요. 하루 한두 번, 한도를 조금 써요', care.look_up),
      el('div', { className: 'btns' }, btn('지금 브리핑 듣기', async () => { note('살펴보고 있어요.'); const text = await call('brief'); page(null); on.briefing({ text }) })),
      ...(set.length ? [el('h2', { textContent: '맞춰 둔 알림' }), ...set.map((r) => row(r.text, r.when, btn('지우기', async () => { await call('drop_reminder', r.id); await again() })))] : []),
      ...(care.rows.length ? [el('h2', { textContent: '오늘 알린 것' }), ...care.rows.map((n) => row(n.text, `${n.at} ${n.about}`,
        ...(n.state === 'done' ? [] : n.acts.slice(0, 1).map((label) => btn(label, async () => { const said = await call('nudge_do', n.id, 0); if (said) note(said); await again() })))))] : []),
      ...(care.muted.length ? [el('h2', { textContent: '알리지 않는 것' }), ...care.muted.map((m) => row(m.who || '전체', (care.about.find((k) => k.key === m.kind) || {}).label || '', btn('다시 알리기', async () => again(await call('hear_again', m.group)))))] : []),
      el('h2', { textContent: '기억하고 있는 것' }), add,
      ...facts.map((f) => {
        const box = el('input', { value: f.text, maxLength: 300 }); box.setAttribute('aria-label', '기억')
        box.onchange = safely(async () => { try { await call('change_fact', f.id, box.value); note('고쳤어요.') } catch (e) { box.value = f.text } })
        return el('div', { className: 'row' }, box, btn('지우기', async () => { await call('forget_fact', f.id); await again() }))
      }),
      ...(deeds.length ? [el('h2', { textContent: '보낸 것, 결제, 삭제' }), ...deeds.map((d) => row(d.said, `${d.at} ${d.what}`)), el('p', { textContent: '트리플이 버튼을 누른 기록이에요. 이 PC에만 있어요. "오늘 뭐 보냈어?"라고 물어봐도 돼요.' }),
        el('div', { className: 'btns' }, btn('기록 지우기', async () => { if (confirm('보낸 것, 결제, 삭제 기록을 모두 지울까요?')) { await call('forget_deeds'); await again() } }))] : []),
      ...(did.length ? [el('h2', { textContent: '최근에 한 일' }), ...did.map((d) => row(d.said, `${d.at} ${d.result}`)), el('div', { className: 'btns' }, btn('모두 지우기', async () => { if (confirm('최근에 한 일을 모두 지울까요?')) { await call('forget_did'); await again() } }))] : []))
  },
  async schedules (rows, what) {
    rows = rows || await call('schedules')
    const when = el('input', { placeholder: '매일 9시' }), task = el('input', { placeholder: '메일 정리해줘' })
    when.setAttribute('aria-label', '언제'); task.setAttribute('aria-label', '할 일')
    const live = el('input', { type: 'checkbox', checked: !!what }); task.value = what || ''
    const form = el('form', { className: 'form' }, when, task, el('label', null, live, '실제로 하기'), el('button', { className: 'btn main', textContent: '예약하기' }))
    form.onsubmit = (e) => { e.preventDefault(); safely(async () => pages.schedules(await call('add_schedule', when.value, task.value, live.checked)))() }
    $('#page').replaceChildren(el('h1', { textContent: '예약' }),
      el('p', { textContent: '정한 시간에 Triple이 알아서 해요. "평일 오전 8시 30분", "내일 15:00"처럼 적어 주세요.' }), form,
      ...(rows.length ? rows.map((r) => row(r.task, `${r.when}, ${r.status}`, ...(r.missed ? [btn('지금 하기', async () => { pages.schedules(await call('missed_schedule', r.id, true)); note('시작했어요. 끝나면 알려 드릴게요.') }, true), btn('건너뛰기', async () => pages.schedules(await call('missed_schedule', r.id, false)))] : []), btn('지우기', async () => pages.schedules(await call('remove_schedule', r.id)))))
        : [el('p', { textContent: '아직 예약이 없어요.' })]))
  },
  async skills (rows) {
    rows = rows || await call('skills')
    $('#page').replaceChildren(el('h1', { textContent: '배운 일' }),
      el('p', { textContent: '한 번 보여주거나 "다음부터 바로 하기"를 누르면 여기에 남고, 다음부터 바로 해요. 보여주려면 대화에서 "이거 배워줘"라고 하세요.' }),
      ...(rows.length ? rows.map((r) => row(r.name, `${r.steps}단계`, btn('하기', () => { page(null); return start(r) }, true),
        btn('고치기', () => pages.skill(r.name)),
        btn('예약', async () => { await pages.schedules(null, startOf(r)); page('schedules') }),
        btn('지우기', async () => { if (confirm(`"${r.name}"을(를) 지울까요?`)) { await pages.skills(await call('forget_skill', r.name)); mine() } })))
        : [el('p', { textContent: '아직 배운 일이 없어요.' })]))
  },
  async skill (name) { // another name, a step left out, other words in one
    const s = await call('skill', name), title = el('input', { value: s.name }); title.setAttribute('aria-label', '이름')
    const steps = s.steps.map((x, i) => {
      const words = x.text === null ? null : el('input', { value: x.text }); if (words) words.setAttribute('aria-label', `${i + 1}단계 ${x.label}`)
      const line = el('div', { className: 'row' }, el('div', null, `${i + 1}. ${x.label}`), ...(words ? [words] : []),
        btn('빼기', () => { line.classList.toggle('out'); line.lastChild.textContent = line.classList.contains('out') ? '다시 넣기' : '빼기' }))
      return { line, get: () => line.classList.contains('out') ? null : { i, ...(words ? { text: words.value } : {}) } }
    })
    const form = el('form', { className: 'edit' }, el('div', { className: 'form' }, title), ...steps.map((x) => x.line),
      el('div', { className: 'btns' }, el('button', { className: 'btn main', textContent: '저장' }), btn('그만두기', () => pages.skills())))
    form.onsubmit = (e) => { e.preventDefault(); safely(async () => {
      const rows = await call('change_skill', s.name, title.value, steps.map((x) => x.get()).filter(Boolean)); await pages.skills(rows); mine(); note('고쳤어요.')
    })() }
    $('#page').replaceChildren(el('h1', { textContent: '배운 일 고치기' }),
      ...(s.said ? [el('p', { textContent: `"${s.said}"(이)라고 하면 시작해요. {쓸 말} 자리에는 그때 말한 것이 들어가요.` })] : []), form)
  },
  async settings (data) {
    const [set, claude, speed, often, words, test, phones] = await Promise.all([data || call('settings'), call('setup'), call('speed'), call('often'), call('misheard'), call('mic_test', 'look'), call('phones')])
    const code = el('input', { placeholder: '폰에 나온 코드', autocomplete: 'off', maxLength: 12 }), where = el('input', { placeholder: '폰 주소 (못 찾을 때만)', autocomplete: 'off' })
    code.setAttribute('aria-label', '폰에 나온 코드'); where.setAttribute('aria-label', '폰 주소')
    const pair = el('form', { className: 'form' }, code, where, el('button', { className: 'btn', textContent: '연결' }))
    pair.onsubmit = (e) => { e.preventDefault(); const b = pair.lastChild; b.disabled = true; safely(async () => { try { await call('pair_phone', code.value, where.value); await pages.settings(); note('폰을 연결했어요.') } finally { b.disabled = false } })() }
    const last = (test.before || [])[0], heard = el('input', { placeholder: '들린 말 (그럼)' }), means = el('input', { placeholder: '맞는 말 (크롬)' })
    heard.setAttribute('aria-label', '들린 말'); means.setAttribute('aria-label', '맞는 말')
    const teach = el('form', { className: 'form' }, heard, means, el('button', { className: 'btn', textContent: '더하기' }))
    teach.onsubmit = (e) => { e.preventDefault(); safely(async () => { await call('teach_word', heard.value, means.value); await pages.settings() })() }
    const switches = set.rows.map((r) => {
      const box = el('input', { type: 'checkbox', checked: r.on }); box.setAttribute('aria-label', r.label)
      box.onchange = safely(async () => { try { await call('set_setting', r.key, box.checked) } catch (e) { box.checked = !box.checked } })
      return row(r.label, r.about, box)
    })
    const state = !claude.claude ? 'Claude Code가 아직 없어요' : claude.signed_in === false ? '로그인이 필요해요' : '내 Claude 요금제로 연결됐어요. API 키는 쓰지 않아요'
    $('#page').replaceChildren(el('h1', { textContent: '설정' }),
      ...(set.problem ? [el('p', { className: 'problem', textContent: '설정 파일에 잘못된 곳이 있어요: ' + set.problem })] : []),
      el('h2', { textContent: 'Claude 연결' }),
      row('Claude', state, ...(claude.claude ? (claude.signed_in === false ? [btn('로그인', () => call('sign_in'), true)] : []) : [btn('설치 방법', () => call('install_claude'), true)])),
      row('클로드 앱과 함께', '기억, 예약, 배운 일, 설정은 클로드 앱의 Triple과 같이 써요'),
      el('h2', { textContent: '사용' }), ...switches,
      el('h2', { textContent: '듣기' }),
      row('내 마이크 시험', last ? `지난번: 20문장 중 ${last.right}개, 보통 ${last.seconds}초` : '20문장을 읽으면 얼마나 빠르고 맞게 듣는지 알려줘요', btn('시험하기', () => mic.open(), true)),
      el('p', { textContent: '자주 틀리게 들리는 말은 한 번 고치면 다음부터 맞게 들어요. 말한 것 아래의 "잘못 들었어요"로도 고칠 수 있어요.' }), teach,
      ...words.map((w) => row(`${w.heard} → ${w.means}`, '', btn('지우기', async () => { await call('forget_word', w.heard); await pages.settings() }))),
      el('h2', { textContent: '휴대폰 연결' }),
      el('p', { textContent: '안드로이드 17 폰에 Triple 앱(릴리즈의 Triple-Phone APK)을 깔고, 앱에서 "PC 연결하기"를 누르고, 나온 코드를 적어 주세요. 폰과 PC가 같은 와이파이에 있어야 해요. 연결한 뒤 "폰에서 유튜브 열어줘"처럼 말하면 돼요.' }), pair,
      ...phones.map((p) => row(p.name, '', btn('연결 확인', async () => note(await call('try_phone', p.phone))), btn('연결 끊기', async () => { await call('forget_phone', p.phone); await pages.settings() }))),
      el('h2', { textContent: '속도' }),
      ...(speed.length ? [el('p', { textContent: '이 PC에서 걸린 시간의 가운데 값이에요. 무엇을 시켰는지는 적지 않아요.' }), speedTable(speed)]
        : [el('p', { textContent: '일을 시키면 걸린 시간이 여기에 나와요.' })]),
      ...(often.length ? [el('h2', { textContent: '자주 시키는 말' }), ...often.map((o) => row(o.said, o.can ? `Claude가 ${o.times}번 했어요. 바로 하게 하면 기다리지 않아요` : `Claude가 ${o.times}번 했어요. 할 때마다 화면을 봐야 해서 Claude가 필요해요`,
        ...(o.can ? [btn('바로 하게 하기', async () => { await call('keep_often', o.said); await pages.settings(); mine(); note('다음부터 바로 할게요.') })] : [])))] : []),
      el('div', { className: 'btns' }, btn('자세한 설정', () => call('more_settings')), btn('점검', () => call('check'))))
  }
}

// the first time ----------------------------------------------------------------------------------------------------
async function setup () {
  const box = $('#setup'), s = await call('setup')
  box.hidden = s.claude && s.signed_in !== false && !s.billing.length && s.chosen
  if (box.hidden) return
  const again = btn('다 했어요', setup)
  if (!s.claude) {
    box.replaceChildren(el('b', { textContent: '먼저 Claude Code를 설치해 주세요' }),
      el('p', { textContent: 'Triple은 Claude로 생각해요. 설치한 뒤 돌아와서 "다 했어요"를 눌러 주세요.' }),
      el('div', { className: 'btns' }, btn('설치 방법 보기', () => call('install_claude'), true), again))
  } else if (s.signed_in === false) {
    box.replaceChildren(el('b', { textContent: 'Claude에 로그인해 주세요' }),
      el('p', { textContent: '새 창에서 로그인해요. 쓰던 Claude 요금제를 그대로 쓰고 API 키는 필요 없어요.' }),
      el('div', { className: 'btns' }, btn('로그인', () => call('sign_in'), true), again))
  } else if (!s.billing.length) { // the first time: else Triple only draws, and seems to do nothing at all
    const choose = (live) => async () => { mode(await call('set_mode', live)); await setup() }
    box.replaceChildren(el('b', { textContent: 'Triple이 정말로 움직여도 될까요?' }),
      el('p', { textContent: '실제 조작은 정말로 클릭하고 입력해요. 보내기, 결제, 삭제는 먼저 물어보고, Esc를 두 번 누르면 바로 멈춰요. 미리보기는 어디를 누를지 그려서 보여 주기만 해요.' }),
      el('div', { className: 'btns' }, btn('실제 조작으로 시작', choose(true), true), btn('미리보기로 둘러보기', choose(false))))
  } else {
    box.replaceChildren(el('b', { textContent: 'API 키 설정을 지워 주세요' }),
      el('p', { textContent: '이대로면 요금이 따로 나올 수 있어서 Triple이 시작하지 않아요: ' + s.billing.join(', ') }),
      el('div', { className: 'btns' }, again))
  }
}

function crew (all) { // the helpers, what each does now, and a stop for each
  $('#crew').hidden = !all.length
  $('#crew').replaceChildren(...all.map((h) => el('div', { className: h.state }, el('i'), el('b', { textContent: h.name }),
    el('span', { textContent: h.state === 'waiting' ? '기다리는 중' : h.step || '일하는 중' }),
    el('button', { type: 'button', title: h.name + ' 멈추기', onclick: safely(() => call('stop_helper', h.id)) }, icon('stop')))))
}

async function begin () {
  const s = await call('start')
  crew(s.crew); called(s.me)
  mode(s.live); $('#model').value = s.model; busy = s.busy; past(s.chats); show(null)
  events(); safely(mine)(); await setup()
  if ($('#setup').hidden) offer(await call('care'))
}
if (window.pywebview && window.pywebview.api) safely(begin)()
else window.addEventListener('pywebviewready', safely(begin), { once: true })
