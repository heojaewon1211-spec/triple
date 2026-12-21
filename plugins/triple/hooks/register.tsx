// The Triple pane inside Claude: listen all the time (answer when called "트리플"), a one-sentence voice
// command, spoken replies, and the acting mode (dry run, drive, guide). The ears and the voice are
// `python -m triple bridge`, held open while the pane needs them; Claude acts through Triple's MCP tools.
import { atom, read, update } from 'claude-code'
import type { Child, EngineInterface, Register } from 'claude-code'

import type { Entry } from '../types'

const PANE = 'triple'
const live = atom({ plugin: 'triple', key: 'live' } as const, false)
const speak = atom({ plugin: 'triple', key: 'speak' } as const, true)
const mode = atom({ plugin: 'triple', key: 'mode' } as const, 'dry')
const state = atom({ plugin: 'triple', key: 'state' } as const, 'idle')
const note = atom({ plugin: 'triple', key: 'note' } as const, '')
const ready = atom({ plugin: 'triple', key: 'ready' } as const, '')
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

async function pythons($: $T): Promise<{ argv: string[]; cwd?: string }[]> {
  const env = await $.process.hookEnv()
  const root = env.CLAUDE_PROJECT_DIR
  const list: { argv: string[]; cwd?: string }[] = []
  if (root) {
    list.push({ argv: [`${root}\\.venv\\Scripts\\python.exe`], cwd: root })
    list.push({ argv: [`${root}/.venv/bin/python`], cwd: root })
  }
  list.push({ argv: ['py', '-3'] }, { argv: ['python'] }, { argv: ['python3'] })
  return list
}

async function findPython($: $T): Promise<{ argv: string[]; cwd?: string } | undefined> {
  for (const one of await pythons($)) {
    try {
      const r = await $.process.run([...one.argv, '-c', 'import triple'], { cwd: one.cwd, timeoutMs: 15000 })
      if (r.exitCode === 0) return one
    } catch {
      // not there: try the next
    }
  }
  return undefined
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
    const py = await findPython($)
    if (!py) {
      await update($, state, () => 'error')
      await update($, note, () => 'Triple이 설치된 Python을 찾지 못했어요. 레포 폴더에서 .venv를 만들고 pip install -e ".[mcp,voice]" 하세요.')
      return undefined
    }
    const opened = await $.process.open({ argv: [...py.argv, '-m', 'triple', 'bridge'], cwd: py.cwd })
    token = opened.token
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
    await addHistory($, { kind: 'heard', text: ev.text })
    await update($, state, () => 'thinking')
    // The user's own spoken words. While Claude works, they join the running turn at its next step.
    void $.prompt.submit({ text: ev.text, asUser: true, wait: false })
  } else if (ev.event === 'stop') {
    await addHistory($, { kind: 'note', text: '멈춤' })
    await update($, state, () => 'stopped')
    if (running) void $.turn.abort({ turnId: running }).catch(() => undefined)
  } else if (ev.event === 'error') {
    await update($, note, () => String(ev.message ?? ''))
    if (String(ev.message ?? '').includes('microphone')) await update($, live, () => false)
  }
}

async function setLive($: $T, on: boolean) {
  await update($, live, () => on)
  await send($, on ? 'live on' : 'live off')
  if (!on) await update($, state, () => 'idle')
}

async function setMode($: $T, m: string) {
  await update($, mode, () => m)
  const py = await findPython($)
  if (!py) return
  // The MCP server reads this before every action (triple/runtime.py).
  await $.process.run([...py.argv, '-c', `from triple.runtime import write_mode; write_mode(${JSON.stringify(m)})`],
    { cwd: py.cwd, timeoutMs: 15000 })
  await addHistory($, { kind: 'note', text: `모드: ${MODES.find(x => x[0] === m)?.[1] ?? m}` })
}

async function checkReadiness($: $T) {
  // `triple doctor --json`: what this PC still needs, shown at the top of the pane with the fix.
  if (checking) return
  checking = true
  const py = await findPython($)
  if (!py) {
    await update($, ready, () => '준비 안 됨 · Triple이 설치된 Python이 없어요 → 레포 폴더에서 .venv 만들고 pip install -e ".[mcp,voice,windows]"')
    return
  }
  try {
    const r = await $.process.run([...py.argv, '-m', 'triple', 'doctor', '--json'], { cwd: py.cwd, timeoutMs: 60000 })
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
    await $.command.register({ name: 'triple', description: 'Open the Triple pane (voice, live listening, mode)' })
    await $.command.register({ name: 'triple-live', description: 'Turn Triple live listening on or off' })
    await $.command.register({ name: 'triple-voice', description: 'Say one request to Triple now' })
    void $.ui.open({ id: PANE, title: 'Triple' })
    // Background work outlives this hook only on a timer; the pane's first drawing also starts it.
    try {
      $.clock.after(0, () => void checkReadiness($))
    } catch {
      // no clock here: the pane starts the check when it is drawn
    }
    return started
  })

  on('command.run', { command: 'triple' }, async $ => {
    await $.ui.open({ id: PANE, title: 'Triple' })
    return { text: 'Triple pane opened.' }
  })
  on('command.run', { command: 'triple-live' }, async $ => {
    const on2 = !(await read($, live))
    await setLive($, on2)
    return { text: on2 ? 'Triple live listening is on: say "트리플, ...".' : 'Triple live listening is off.' }
  })
  on('command.run', { command: 'triple-voice' }, async $ => {
    await send($, 'once')
    return { text: 'Triple is listening for one request.' }
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      running = e.turnId
      await update($, state, () => 'thinking')
    }
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    if (e.tool.startsWith('mcp__triple__')) {
      // Only the pane's display: a failure here must never hold up the tool call.
      void update($, state, () => 'working').catch(() => undefined)
      void update($, note, () => e.tool.slice('mcp__triple__'.length)).catch(() => undefined)
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    if (e.agentId === undefined) {
      running = undefined
      const listening = await read($, live)
      await update($, state, () => (listening ? 'live' : 'done'))
      const answer = (e.answer ?? '').trim()
      if (answer) {
        const first = sentences(answer).slice(0, 3)
        await addHistory($, { kind: 'done', text: first.join(' ').slice(0, 160) })
        if (token && (await read($, speak))) {
          for (const s of first) await send($, `say ${s.replace(/\n/g, ' ')}`)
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
    if (!checking) void checkReadiness($)
    const [word, color] = WORDS[st] ?? ['대기', C.dry]
    const room = Math.max(3, (e.viewport?.rows ?? 24) - 14)

    return (
      <Box flexDirection="column" gap="sm">
        <Box gap="sm">
          <Text color={color} bold>∴ Triple</Text>
          <Text color={color}>{word}</Text>
          {n !== '' && <Text dimColor>{n}</Text>}
        </Box>

        {readyLine !== '' && (
          <Text color={readyLine.includes('준비 완료') ? C.done : C.paused}>{readyLine}</Text>
        )}

        <Box gap="sm">
          <Button key="live" onPress={() => setLive($, !isLive)}>
            {isLive ? '라이브 끄기' : '라이브 켜기'}
          </Button>
          <Button key="once" onPress={() => send($, 'once')}>음성 명령</Button>
          <Button key="speak" onPress={() => update($, speak, v => !v)}>
            {isSpeaking ? '답 읽기 끄기' : '답 읽기 켜기'}
          </Button>
        </Box>

        <Box gap="sm">
          <Text dimColor>모드</Text>
          {MODES.map(([id, label]) => (
            <Button key={`mode-${id}`} onPress={() => setMode($, id)}>
              {m === id ? `● ${label}` : label}
            </Button>
          ))}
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

        <Text dimColor>Esc 두 번: 중지 · "멈춰"라고 말해도 멈춰요 · 실행 모드에서만 실제로 클릭해요</Text>
      </Box>
    )
  })
}
