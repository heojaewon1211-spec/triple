// The Triple pane inside Claude: listen all the time (answer when called "트리플"), a one-sentence voice
// command, spoken replies, and the acting mode (dry run, drive, guide). The ears and the voice are
// `python -m triple bridge`, held open while the pane needs them; Claude acts through Triple's MCP tools.
import { atom, read, update } from 'claude-code'
import type { Child, EngineInterface, Register } from 'claude-code'

import type { Entry } from '../types'

const VERSION = '2.10.0' // this plugin's own (tests/test_versions.py keeps it equal to plugin.json and Triple)
const RELEASES = 'https://github.com/heojaewon1211-spec/triple/releases/latest'
const PANE = 'triple'
const VOICE = 'triple-voice' // the voice popup: one request, then it closes
const live = atom({ plugin: 'triple', key: 'live' } as const, false)
const speak = atom({ plugin: 'triple', key: 'speak' } as const, true)
const mode = atom({ plugin: 'triple', key: 'mode' } as const, 'dry')
const state = atom({ plugin: 'triple', key: 'state' } as const, 'idle')
const note = atom({ plugin: 'triple', key: 'note' } as const, '')
const ready = atom({ plugin: 'triple', key: 'ready' } as const, '')
const heard = atom({ plugin: 'triple', key: 'heard' } as const, '')
const old = atom({ plugin: 'triple', key: 'old' } as const, '') // Triple and this plugin differ: what to update
const popup = atom({ plugin: 'triple', key: 'popup' } as const, false)
const fast = atom({ plugin: 'triple', key: 'fast' } as const, false) // ⚡ the fastest preset
const history = atom({ plugin: 'triple', key: 'history' } as const, [] as Entry[], { shape: 'history-1' })

// Triple's palette (see triple/overlay.py): blue graphite, teal acting, violet dry run, amber, red, mint.
const C = { ink: '#1B2230', live: '#19C2B0', dry: '#9A8CFF', paused: '#FFB020', error: '#FF5A5F', done: '#7BE495' }
const WORDS: Record<string, [string, string]> = {
  idle: ['대기', C.dry],
  live: ['라이브 · "트리플"이라고 부르세요', C.live],
  listening: ['듣는 중', C.live],
  transcribing: ['받아 적는 중', C.live],
  thinking: ['생각 중', C.live],
  working: ['작업 중', C.live],
  done: ['완료', C.done],
  stopped: ['멈춤', C.paused],
  error: ['오류', C.error],
  off: ['대기', C.dry],
}
const MODES: [string, string][] = [['dry', '미리보기'], ['drive', '실행'], ['background', '백그라운드'], ['guide', '안내']]

let token: Child | undefined // the held `triple bridge`
let starting: Promise<Child | undefined> | undefined
let running: string | undefined // the main loop's turn, for 멈춰
let checking = false // the readiness check has been started

type $T = EngineInterface

// Triple's Python is found when the person asks for Triple (/triple, a button) and remembered: a Python that
// ran Triple before on this PC (a .venv in any folder), the MSI's, or py -3. The open folder's own .venv is
// used only when chosen. Every run is isolated (-I), so the current folder's code is not loaded.
type Py = { argv: string[]; cwd?: string }
let py: Py | undefined

async function findPython($: $T): Promise<Py | undefined> {
  if (py) return py
  try {
    const stored = await $.store.get('python')
    if (typeof stored === 'string' && stored) py = JSON.parse(stored) as Py
  } catch {
    py = undefined
  }
  return py
}

function runPy(one: Py, ...args: string[]): string[] {
  return [...one.argv, '-I', ...args]
}

// The Python the Triple MSI installed, which it names in the TRIPLE_PYTHON variable (as the MCP launcher reads it).
async function msiPython($: $T): Promise<string | undefined> {
  try {
    const r = await $.process.run(['cmd', '/d', '/c', 'echo %TRIPLE_PYTHON%'], { timeoutMs: 10000 })
    const path = r.stdout.trim()
    return r.exitCode === 0 && path && !path.includes('%') ? path : undefined
  } catch {
    return undefined
  }
}

// The Pythons that ran Triple on this PC, last used first (triple/where.py writes the list).
// `cd` takes a path with spaces without quotes, which would not survive the trip through cmd /c.
async function knownPythons($: $T): Promise<string[]> {
  try {
    const r = await $.process.run(['cmd', '/d', '/c', 'cd /d %APPDATA%\\triple&& type python.txt'], { timeoutMs: 10000 })
    if (r.exitCode !== 0) return []
    return r.stdout.split(/\r?\n/).map(s => s.trim()).filter(s => /^[A-Za-z]:\\.*python[^\\]*\.exe$/i.test(s))
  } catch {
    return []
  }
}

async function hasTriple($: $T, one: Py): Promise<boolean> {
  try {
    const r = await $.process.run(runPy(one, '-c', 'import triple'), { cwd: one.cwd, timeoutMs: 20000 })
    return r.exitCode === 0
  } catch {
    return false
  }
}

// A cloud session runs on a Linux machine: Triple there could not see or touch the person's screen.
async function notWindows($: $T): Promise<boolean> {
  try {
    const r = await $.process.run(['uname', '-s'], { timeoutMs: 10000 })
    return r.exitCode === 0 && /^(Linux|Darwin)/.test(r.stdout.trim())
  } catch {
    return false
  }
}

const CLOUD = '이 세션은 내 Windows PC가 아니라 클라우드(또는 다른 컴퓨터)에서 돌고 있어서 Triple이 내 화면을 볼 수 없어요. 새 세션을 만들 때 "로컬(Local)"을 고르고 /triple을 다시 하세요.'
const NOT_FOUND = '이 PC에서 Triple을 찾지 못했어요. 설치 프로그램(MSI)이나 Setup-Venv.cmd로 설치한 뒤 다시 /triple을 하세요.'

// Find Triple without asking. The remembered Python is checked too: its .venv may have been moved or deleted.
let finding: Promise<string> | undefined
function autoPython($: $T): Promise<string> {
  finding ??= findAuto($).finally(() => {
    finding = undefined
  })
  return finding
}

// '' when a Python is ready, else what to tell the person.
async function findAuto($: $T): Promise<string> {
  const before = await findPython($)
  if (before && (await hasTriple($, before))) return ''
  const paths = await knownPythons($)
  const msi = await msiPython($)
  if (msi) paths.push(msi)
  for (const one of [...paths.map((path): Py => ({ argv: [path] })), { argv: ['py', '-3'] }]) {
    if (await hasTriple($, one)) {
      await usePython($, one)
      return ''
    }
  }
  const why = (await notWindows($)) ? CLOUD : NOT_FOUND
  await update($, note, () => why)
  return why
}

async function usePython($: $T, one: Py) {
  py = one
  await $.store.set('python', JSON.stringify(one))
  await update($, note, () => '')
  checking = false
  await checkReadiness($)
  await readMode($)
}

async function choosePython($: $T, which: 'venv' | 'system'): Promise<boolean> {
  const env = await $.process.hookEnv()
  const root = env.CLAUDE_PROJECT_DIR ?? ''
  const msi = which === 'system' ? await msiPython($) : undefined
  const options: Py[] = which === 'venv'
    ? [{ argv: [`${root}\\.venv\\Scripts\\python.exe`], cwd: root }]
    : [...(msi ? [{ argv: [msi] }] : []), { argv: ['py', '-3'] }]
  let one: Py | undefined
  for (const option of options) {
    if (await hasTriple($, option)) {
      one = option
      break
    }
  }
  if (!one) {
    await update($, note, () => (which === 'venv'
      ? '이 폴더의 .venv에 Triple이 없어요. pip install -e ".[mcp,voice,windows]" 후 다시 누르세요.'
      : '설치된 Python에 Triple이 없어요. Triple 설치 프로그램(MSI)을 설치하거나 py -3에 설치하세요.'))
    return false
  }
  await usePython($, one)
  return true
}

// 설정: Triple's settings window, in its own process (--detach), so it stays when this command ends.
async function openSettings($: $T) {
  await update($, note, () => '설정 창을 여는 중…')
  if (await autoPython($)) return // the note says what is missing
  const one = py as Py
  const run = (...args: string[]) =>
    $.process.run(runPy(one, '-m', 'triple', 'config', ...args), { cwd: one.cwd, timeoutMs: 20000 })
  try {
    const r = await run('--detach')
    if (r.exitCode === 0) {
      await update($, note, () => '설정 창을 열었어요. 저장한 뒤 라이브를 껐다 켜세요.')
      return
    }
    if (r.stderr.includes('unrecognized arguments')) { // Triple before 0.3.0: its settings are a file in Notepad
      await run()
      await update($, note, () => `이 Triple은 옛 버전이라 설정 창이 없어서 설정 파일을 열었어요. Triple을 업데이트하세요: ${one.argv.join(' ')}`)
      return
    }
    const last = r.stderr.trim().split(/\r?\n/).pop() ?? ''
    await update($, note, () => `설정 창을 열지 못했어요: ${last.slice(0, 300) || `종료 코드 ${r.exitCode}`} (${one.argv.join(' ')})`)
  } catch (err) {
    await update($, note, () => `설정 창을 열지 못했어요: ${String(err).slice(0, 300)} (${one.argv.join(' ')})`)
  }
}

async function readMode($: $T) {
  const one = await findPython($)
  if (!one) return
  try {
    const r = await $.process.run(runPy(one, '-c', 'from triple.runtime import read_mode; print(read_mode() or "")'),
      { cwd: one.cwd, timeoutMs: 20000 })
    const m = r.stdout.trim()
    if (MODES.some(x => x[0] === m)) await update($, mode, () => m)
  } catch {
    // keep what the pane shows
  }
}

async function addHistory($: $T, entry: Entry) {
  await update($, history, list => [...list, entry].slice(-30))
}

async function send($: $T, line: string) {
  const t = await ensureBridge($)
  if (t) await $.process.send({ token: t, text: `${line}\n` })
}

async function ensureBridge($: $T): Promise<Child | undefined> {
  if (token) return token
  if (starting) return starting
  starting = (async () => {
    const one = await findPython($)
    if (!one) {
      await update($, note, () => '먼저 위에서 Triple이 쓸 Python을 고르세요.')
      return undefined
    }
    const opened = await $.process.open({ argv: runPy(one, '-m', 'triple', 'bridge'), cwd: one.cwd })
    token = opened.token
    // Started plain, then told: so ⚡ off later goes back to the normal settings.
    if (await read($, fast)) await $.process.send({ token, text: 'fast on\n' }).catch(() => undefined)
    void readLoop($, opened.token)
    return token
  })()
  try {
    return await starting
  } finally {
    starting = undefined
  }
}

async function readLoop($: $T, t: Child) {
  let buffer = ''
  for (;;) {
    let piece: any
    try {
      piece = await $.process.read({ token: t })
    } catch {
      break
    }
    if ('exit' in piece) break
    if (!('text' in piece) || piece.stream !== 'stdout') continue
    buffer += piece.text
    let nl = buffer.indexOf('\n')
    while (nl >= 0) {
      const line = buffer.slice(0, nl).trim()
      buffer = buffer.slice(nl + 1)
      if (line) await onBridge($, line)
      nl = buffer.indexOf('\n')
    }
  }
  if (token === t) token = undefined
  await $.process.close({ token: t }).catch(() => undefined)
  await update($, live, () => false)
}

async function onBridge($: $T, line: string) {
  let ev: any
  try {
    ev = JSON.parse(line)
  } catch {
    return
  }
  if (ev.event === 'state') {
    await update($, state, () => (ev.state === 'off' ? 'idle' : ev.state))
  } else if (ev.event === 'heard' && typeof ev.text === 'string') {
    // Heard at once, before Claude's first words: the same short "네." as `triple voice`.
    if (await read($, speak)) await send($, 'say 네.')
    const said = typeof ev.said === 'string' ? ev.said : ev.text // without what Triple adds for Claude
    await addHistory($, { kind: 'heard', text: said })
    if (await read($, popup)) {
      await update($, heard, () => said)
      closePopupSoon($)
    }
    await update($, state, () => 'thinking')
    // The user's own spoken words, with what Triple did already. While Claude works, they join the running turn at its next step.
    void $.prompt.submit({ text: ev.text, asUser: true, wait: false })
  } else if (ev.event === 'opened' && typeof ev.name === 'string') {
    // A named site opened while the sentence was still being spoken (a preview only shows it).
    await addHistory($, { kind: 'note', text: `${ev.name} 열기${ev.dry ? ' (미리보기)' : ''}` })
  } else if (ev.event === 'acted' && typeof ev.text === 'string') {
    // A simple command the bridge did at once, without Claude: nothing to submit.
    await addHistory($, { kind: 'heard', text: ev.text })
    await addHistory($, { kind: 'done', text: String(ev.label ?? '') })
    if (await read($, popup)) {
      await update($, heard, () => ev.text)
      closePopupSoon($)
    }
  } else if (ev.event === 'stop') {
    await addHistory($, { kind: 'note', text: '멈춤' })
    await update($, state, () => 'stopped')
    if (running) void $.turn.abort({ turnId: running }).catch(() => undefined)
  } else if (ev.event === 'note' && typeof ev.message === 'string') {
    // Progress worth seeing, such as the speech model's first download, and when it is ready.
    await update($, note, () => ev.message)
  } else if (ev.event === 'error') {
    await update($, note, () => String(ev.message ?? ''))
    if (String(ev.message ?? '').includes('microphone')) await update($, live, () => false)
  }
}

// The 🎙 button: a small popup listens for one sentence, shows it, sends it to the chat as the user's own
// words, and closes. Escape closes it at any time.
async function voiceCommand($: $T): Promise<boolean> {
  if (!(await findPython($)) && (await autoPython($))) return false
  await update($, heard, () => '')
  await update($, popup, () => true)
  await update($, state, () => 'listening')
  void $.ui.open({ id: VOICE, title: 'Triple 말하기', focus: true, closeOnEscape: true, placement: 'widget', rows: 6 })
    .catch(() => undefined)
  await send($, 'once')
  return true
}

function closePopupSoon($: $T) {
  const close = () => {
    void update($, popup, () => false).catch(() => undefined)
    void $.ui.close({ id: VOICE }).catch(() => undefined)
  }
  try {
    $.clock.after(1500, close) // long enough to read what was heard
  } catch {
    close()
  }
}

async function askMode($: $T) {
  const labels = MODES.map(x => x[1])
  const picked = await $.ui.ask('Triple이 어떻게 움직일까요?', { header: '모드', options: labels }).catch(() => undefined)
  const one = MODES.find(x => x[1] === picked)
  if (one) await setMode($, one[0])
}

function toolName(tool: string): string | undefined {
  // mcp__triple__click (the repo's .mcp.json) or mcp__plugin_triple_triple__click (the plugin's own server).
  const m = /^mcp__(?:plugin_triple_)?triple__(.+)$/.exec(tool)
  return m ? m[1] : undefined
}

// ⚡ The fastest preset, inside Claude: Claude's replies in this chat on Haiku thinking little (turn.step),
// the ears and voice of the bridge quicker, and Triple's mouse and typing at full speed (runtime.json).
async function setFast($: $T, on: boolean) {
  await update($, fast, () => on)
  await $.store.set('fast', on ? '1' : '').catch(() => undefined)
  if (token) await send($, on ? 'fast on' : 'fast off')
  const one = await findPython($)
  if (one) {
    const code = `from triple.runtime import write_fast; write_fast(${on ? 'True' : 'False'})`
    const r = await $.process.run(runPy(one, '-c', code), { cwd: one.cwd, timeoutMs: 20000 }).catch(() => undefined)
    if (!r || r.exitCode !== 0) await update($, note, () => '마우스 속도는 다음 동작부터 바뀌지 못했어요. 다시 눌러 주세요.')
  }
  await update($, note, n => (on ? '⚡ 가장 빠르게: Haiku로 답하고, 마우스는 바로 움직여요' : n.startsWith('⚡') ? '' : n))
  await addHistory($, { kind: 'note', text: on ? '⚡ 가장 빠르게 켬' : '⚡ 가장 빠르게 끔' })
}

// Triple (the MSI or a .venv) and this plugin are updated apart; an old half fails in odd ways, so say so.
function compare(a: string, b: string): number {
  const [x, y] = [a, b].map(v => v.split('.').map(Number))
  for (let i = 0; i < 3; i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) - (y[i] ?? 0)
  return 0
}

async function checkVersion($: $T, one: Py) {
  let said = ''
  try {
    const r = await $.process.run(runPy(one, '-c', 'import triple; print(triple.__version__)'), { cwd: one.cwd, timeoutMs: 20000 })
    const version = r.stdout.trim()
    if (r.exitCode === 0 && /^\d+(\.\d+)+$/.test(version)) {
      const d = compare(version, VERSION)
      if (d < 0) said = `트리플 ${version}, 플러그인 ${VERSION}: 트리플이 옛 버전이에요. 새 트리플을 설치하세요.`
      if (d > 0) said = `트리플 ${version}, 플러그인 ${VERSION}: 플러그인이 옛 버전이에요. Claude 앱의 플러그인 목록에서 triple을 업데이트하세요.`
    }
  } catch {
    // not known: say nothing
  }
  await update($, old, () => said)
}

async function openDownload($: $T) {
  const one = await findPython($)
  if (!one) return
  const code = `import webbrowser; raise SystemExit(0 if webbrowser.open('${RELEASES}') else 1)`
  const r = await $.process.run(runPy(one, '-c', code), { cwd: one.cwd, timeoutMs: 20000 }).catch(() => undefined)
  if (!r || r.exitCode !== 0) await update($, note, () => `브라우저를 열지 못했어요: ${RELEASES}`)
}

async function setLive($: $T, on: boolean) {
  await update($, live, () => on)
  await send($, on ? 'live on' : 'live off')
  if (!on) await update($, state, () => 'idle')
}

async function setMode($: $T, m: string) {
  const one = await findPython($)
  if (!one) {
    await update($, note, () => '먼저 위에서 Triple이 쓸 Python을 고르세요.')
    return
  }
  // The MCP server reads this before every action (triple/runtime.py); the pane shows it only once written.
  const r = await $.process.run(runPy(one, '-c', `from triple.runtime import write_mode; write_mode(${JSON.stringify(m)})`),
    { cwd: one.cwd, timeoutMs: 20000 }).catch(() => undefined)
  if (!r || r.exitCode !== 0) {
    await update($, note, () => '모드를 바꾸지 못했어요. 다시 눌러 주세요.')
    return
  }
  await update($, mode, () => m)
  await update($, note, () => (m === 'drive' || m === 'background' ? '첫 동작 전에 화면에서 한 번 확인해요' : ''))
  await addHistory($, { kind: 'note', text: `모드: ${MODES.find(x => x[0] === m)?.[1] ?? m}` })
}

async function checkReadiness($: $T) {
  // `triple doctor --json`: what this PC still needs, shown at the top of the pane with the fix.
  if (checking) return
  checking = true
  const one = await findPython($)
  if (!one) {
    checking = false
    return
  }
  await checkVersion($, one)
  try {
    const r = await $.process.run(runPy(one, '-m', 'triple', 'doctor', '--json'), { cwd: one.cwd, timeoutMs: 60000 })
    const report = JSON.parse(r.stdout)
    const missing = (report.checks ?? []).filter((c: any) => !c.ok && !c.optional)
    const head = `준비 ${report.passed}/${report.total}`
    await update($, ready, () =>
      missing.length === 0 ? `${head} · 준비 완료` : `${head} · ${missing[0].label}: ${missing[0].fix}`)
  } catch {
    await update($, ready, () => '')
  }
}

function sentences(text: string): string[] {
  return text.replace(/```[\s\S]*?```/g, ' ').replace(/[#*_`>|]/g, ' ').split(/(?<=[.!?。])\s+|\n+/)
    .map(s => s.trim()).filter(Boolean)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.command.register({ name: 'triple', description: 'Triple 창 열기 (음성, 라이브, 모드)' })
    await $.command.register({ name: 'triple-live', description: '라이브(계속 듣기) 켜기·끄기' })
    await $.command.register({ name: 'triple-voice', description: '지금 한 문장 말하기' })
    await $.command.register({ name: 'triple-mode', description: '움직이는 방식 고르기: 미리보기, 실행, 백그라운드, 안내' })
    await $.command.register({ name: 'triple-python', description: 'Triple이 설치된 곳 고르기: 설치된 Python(기본) 또는 venv' })
    await $.command.register({ name: 'triple-fast', description: '⚡ 가장 빠르게 켜기·끄기' })
    try {
      if ((await $.store.get('fast')) === '1') await update($, fast, () => true) // remembered across sessions
    } catch {
      // nothing stored
    }
    void $.ui.open({ id: PANE, title: 'Triple' })
    // Background work outlives this hook only on a timer; the pane's first drawing also starts it.
    try {
      $.clock.after(0, () => void checkReadiness($).then(() => readMode($)))
    } catch {
      // no clock here: the pane starts the check when it is drawn
    }
    return started
  })

  on('command.run', { command: 'triple' }, async $ => {
    // Say what really happened: a pane can be open but undrawn (no surface that seats panes, a narrow window).
    const r = await $.ui.open({ id: PANE, title: 'Triple', placement: 'widget' }).catch(
      (err: unknown) => ({ isPlaced: false as const, reason: String(err) }))
    const missing = await autoPython($)
    if (missing) return { text: missing } // nothing else works without it
    const lines = [r.isPlaced
      ? `Triple 창을 열었어요. (${(py?.argv ?? []).join(' ')})`
      : `여기서는 Triple 창을 보여줄 자리가 없어요(${'reason' in r ? r.reason : '이유 모름'}). 창을 넓히고 /triple을 다시 하세요.`]
    const update2 = await read($, old)
    if (update2) lines.push(update2.includes('새 트리플') ? `${update2} ${RELEASES}` : update2)
    if (!r.isPlaced) {
      const m = await read($, mode)
      lines.push(`라이브: ${(await read($, live)) ? '켜짐' : '꺼짐'} · 모드: ${MODES.find(x => x[0] === m)?.[1] ?? m}`)
      lines.push('창 없이도 돼요: /triple-voice(한 문장 말하기), /triple-live(계속 듣기), /triple-mode(모드), /triple-fast(빠르게)')
    }
    return { text: lines.join('\n') }
  })
  on('command.run', { command: 'triple-live' }, async $ => {
    const on2 = !(await read($, live))
    if (on2 && !(await findPython($))) {
      const missing = await autoPython($)
      if (missing) return { text: missing }
    }
    await setLive($, on2)
    return { text: on2 ? '라이브를 켰어요. "트리플, 메모장 열어줘"처럼 말하세요.' : '라이브를 껐어요.' }
  })
  on('command.run', { command: 'triple-voice' }, async $ => {
    if (!(await voiceCommand($))) {
      return { text: await read($, note) }
    }
    return { text: '듣고 있어요. 한 문장 말하세요.' }
  })
  // Choosing Python without the pane (it cannot always be drawn): /triple-python [system|venv]
  on('command.run', { command: 'triple-python' }, async ($, e) => {
    const which = e.args.trim().toLowerCase() === 'venv' ? 'venv' : 'system'
    const ok = await choosePython($, which)
    return {
      text: ok
        ? `이제 ${which === 'venv' ? '이 폴더의 .venv' : '설치된 Python'}으로 Triple을 써요. (${(py?.argv ?? []).join(' ')})`
        : which === 'venv'
          ? `이 폴더(${(await $.process.hookEnv()).CLAUDE_PROJECT_DIR ?? '열린 폴더 없음'})의 .venv에 Triple이 없어요. Triple 폴더에서 Setup-Venv.cmd를 실행한 뒤 /triple-python venv를 다시 하세요.`
          : `설치된 Triple이 없어요(MSI와 py -3 모두). 설치 프로그램을 받아 설치한 뒤 /triple을 다시 하세요: ${RELEASES}`,
    }
  })
  on('command.run', { command: 'triple-fast' }, async $ => {
    const on2 = !(await read($, fast))
    await setFast($, on2)
    return { text: on2 ? '⚡ 가장 빠르게 켰어요: Haiku로 답하고, 마우스는 바로 움직여요.' : '⚡ 가장 빠르게를 껐어요.' }
  })
  // While ⚡ is on, the main conversation's model requests go to Haiku thinking little; subagents keep theirs.
  on('turn.step', async function* ($, e, next) {
    if (e.agentId !== undefined || !(await read($, fast))) return yield* next(e)
    return yield* next({ ...e, model: 'haiku', ...(e.effort !== undefined ? { effort: 'low' as const } : {}) })
  })
  on('command.run', { command: 'triple-mode' }, async $ => {
    await askMode($)
    const m = await read($, mode)
    return { text: `Triple 모드: ${MODES.find(x => x[0] === m)?.[1] ?? m}` }
  })

  // Beside the prompt: 🎤 one voice request (popup), ●/○ live listening, ∴ the Triple pane (hooks/beside.tsx).
  on('ui.render', { component: 'BesidePrompt' }, async ($, e, next) => {
    if ((e.props.maxColumns ?? 0) < 12) return next(e)
    const els = $.ui.resolve(e)
    if (!('Client' in els)) return next(e) // only the terminal and the desktop draw this cell
    const { Client } = els
    const isLive = await read($, live)
    const isFast = await read($, fast)
    return <Client key="triple-beside" module="./beside.tsx" props={{ live: isLive, fast: isFast }} />
  })
  on('ui.message', async ($, e, next) => {
    if (e.element !== 'triple-beside') return next(e)
    const press = (e.data as any)?.press
    if (press === 'voice') await voiceCommand($)
    else if (press === 'live') await setLive($, !(await read($, live)))
    else if (press === 'pane') void $.ui.open({ id: PANE, title: 'Triple' }).catch(() => undefined)
    else if (press === 'fast') await setFast($, !(await read($, fast)))
    return {}
  })

  // Above the prompt while live listening is on: one band that says so, with the way to stop it.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey || !(await read($, live))) return next(e)
    const { Box, Text, Button } = $.ui.resolve(e)
    const st = await read($, state)
    const [word, color] = WORDS[st] ?? ['라이브', C.live]
    return (
      <Box gap="sm">
        <Text color={C.live} bold>● Triple</Text>
        <Text color={color}>{word}</Text>
        <Button key="band-off" onPress={() => setLive($, false)}>끄기</Button>
      </Box>
    )
  })

  // The voice popup.
  on('ui.render', { component: 'Pane', requestId: VOICE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const st = await read($, state)
    const said = await read($, heard)
    const n = await read($, note)
    const [word, color] = said ? ['보냈어요', C.done] : (WORDS[st] ?? ['듣는 중', C.live])
    return (
      <Box flexDirection="column" gap="sm">
        <Box gap="sm">
          <Text color={C.live} bold>∴</Text>
          <Text color={color}>{word}</Text>
        </Box>
        {said !== ''
          ? <Text color={C.live}>▶ {said}</Text>
          : <Text dimColor>지금 말하세요. 예: "메모장 열어줘"</Text>}
        {n !== '' && st === 'error' && <Text color={C.error}>{n}</Text>}
        <Box gap="sm">
          <Button key="voice-again" onPress={() => voiceCommand($)}>다시 듣기</Button>
          <Button key="voice-close" onPress={() => { void send($, 'once off').catch(() => undefined); void update($, popup, () => false); void $.ui.close({ id: VOICE }) }}>닫기</Button>
        </Box>
      </Box>
    )
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      running = e.turnId
      if (token) void send($, 'busy on').catch(() => undefined) // Claude acts now: no simple commands beside it
      await update($, state, () => 'thinking')
    }
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const name = toolName(e.tool)
    if (name) {
      // Only the pane's display: a failure here must never hold up the tool call.
      void update($, state, () => 'working').catch(() => undefined)
      void update($, note, () => name).catch(() => undefined)
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    if (e.agentId === undefined) {
      running = undefined
      if (token) void send($, 'busy off').catch(() => undefined)
      const listening = await read($, live)
      await update($, state, () => (listening ? 'live' : 'done'))
      const answer = (e.answer ?? '').trim()
      if (answer) {
        const first = sentences(answer).slice(0, 3)
        await addHistory($, { kind: 'done', text: first.join(' ').slice(0, 160) })
        if (token && (await read($, speak))) {
          for (const s of first) await send($, `say ${s.replace(/[\r\n\u2028\u2029]+/g, ' ')}`)
        } else if (token) {
          await send($, 'touch')
        }
      }
    }
    return done
  })

  on('session.end', async ($, e, next) => {
    if (token) await $.process.send({ token, text: 'quit\n' }).catch(() => undefined)
    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const isLive = await read($, live)
    const isSpeaking = await read($, speak)
    const m = await read($, mode)
    const st = await read($, state)
    const n = await read($, note)
    const list = await read($, history)
    const readyLine = await read($, ready)
    const oldLine = await read($, old)
    const isFast = await read($, fast)
    const chosen = await findPython($)
    if (chosen && !checking) void checkReadiness($).then(() => readMode($))
    const [word, color] = WORDS[st] ?? ['대기', C.dry]
    const room = Math.max(3, (e.viewport?.rows ?? 24) - 14)

    return (
      <Box flexDirection="column" gap="sm">
        <Box gap="sm">
          <Text color={color} bold>∴ Triple</Text>
          <Text color={color}>{word}</Text>
          {isFast && <Text color={C.paused} bold>⚡ 가장 빠르게</Text>}
          {n !== '' && <Text dimColor>{n}</Text>}
        </Box>

        {!chosen && (
          <Box gap="sm">
            <Text color={C.paused}>Triple이 설치된 곳</Text>
            <Button key="py-auto" onPress={() => autoPython($)}>자동으로 찾기</Button>
            <Button key="py-venv" onPress={() => choosePython($, 'venv')}>이 폴더의 .venv</Button>
            <Button key="py-system" onPress={() => choosePython($, 'system')}>설치된 Python</Button>
          </Box>
        )}
        {oldLine !== '' && (
          <Box gap="sm">
            <Text color={C.paused}>{oldLine}</Text>
            {oldLine.includes('새 트리플') && <Button key="update" onPress={() => openDownload($)}>다운로드 페이지</Button>}
          </Box>
        )}
        {readyLine !== '' && (
          <Text color={readyLine.includes('준비 완료') ? C.done : C.paused}>{readyLine}</Text>
        )}

        <Box gap="sm">
          <Button key="live" onPress={() => setLive($, !isLive)}>
            {isLive ? '라이브 끄기' : '라이브 켜기'}
          </Button>
          <Button key="once" onPress={() => voiceCommand($)}>음성 명령</Button>
          <Button key="speak" onPress={() => update($, speak, v => !v)}>
            {isSpeaking ? '답 읽기 끄기' : '답 읽기 켜기'}
          </Button>
          <Button key="fast" onPress={() => setFast($, !isFast)}>
            {isFast ? '⚡ 빠르게 끄기' : '⚡ 가장 빠르게'}
          </Button>
        </Box>

        <Box gap="sm">
          <Text dimColor>모드</Text>
          {MODES.map(([id, label]) => (
            <Button key={`mode-${id}`} onPress={() => setMode($, id)}>
              {m === id ? `● ${label}` : label}
            </Button>
          ))}
          <Button key="settings" onPress={() => openSettings($)}>설정</Button>
        </Box>

        <Box flexDirection="column">
          {list.length === 0 && <Text dimColor>"트리플, 메모장 열어줘"처럼 말하거나 음성 명령을 누르세요.</Text>}
          {list.slice(-room).map((one, i) => (
            <Text key={`h-${i}`} color={one.kind === 'heard' ? C.live : undefined} dimColor={one.kind === 'note'}>
              {one.kind === 'heard' ? '▶ ' : one.kind === 'done' ? '✓ ' : '· '}
              {one.text}
            </Text>
          ))}
        </Box>

        <Text dimColor>Esc 두 번이나 "멈춰": 중지 · 실행과 백그라운드는 실제로 조작해요 · 안내는 가리키기만 해요</Text>
      </Box>
    )
  })
}
