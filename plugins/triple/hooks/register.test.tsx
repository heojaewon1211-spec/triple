import { expect, test } from 'claude-code/testing'

const PANE = {
  plugin: 'triple',
  component: 'Pane',
  requestId: 'triple',
  props: {
    title: 'Triple',
    isFocused: false,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 30 },
    view: {},
  },
} as const

const opens: string[][] = [] // argv of every process.open
const runs: string[][] = [] // argv of every process.run
let runFor: ((argv: string[]) => any) | undefined // a test's own answer to process.run, else the default

async function settle() {
  // Let the pane's background work (the bridge's read loop, the readiness check) run.
  for (let i = 0; i < 50; i++) await Promise.resolve()
}

function engine(on: any, script: string[], sent: string[], submitted: any[], python = true, opened: any[] = [], hold = false, placed = true, runExit = 0) {
  // The engine beneath the plugin: Triple's Python is found, the bridge is opened and says `script`.
  const lines = [...script]
  on('command.register', (_: any, e: any) => ({ value: { command: e.name } }))
  on('ui.open', (_: any, e: any) => {
    opened.push(e)
    return { value: placed ? { isPlaced: true } : { isPlaced: false, reason: 'no surface places panes' } }
  })
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PROJECT_DIR: 'C:\\triple' } }))
  const stored: Record<string, string> = python ? { python: JSON.stringify({ argv: ['py', '-3'] }) } : {}
  on('store.get', (_: any, e: any) => ({ value: stored[e.key] }))
  on('store.set', (_: any, e: any) => {
    stored[e.key] = e.value
    return { value: { isSet: true } }
  })
  on('process.close', () => ({ value: undefined }))
  on('process.run', (_: any, e: any) => (runs.push(e.argv), runFor?.(e.argv) ?? {
    value: {
      exitCode: runExit,
      stderr: '',
      // Finding Python reads only the exit code; `triple doctor --json` reads this report.
      stdout: JSON.stringify({ ready: false, passed: 7, total: 8, checks: [{ id: 'mic', label: '마이크', ok: false, fix: '마이크를 연결하세요' }] }),
    },
  }))
  on('process.open', (_: any, e: any) => {
    opens.push(e.argv)
    return { value: { token: 'bridge-1' } }
  })
  on('process.send', (_: any, e: any) => {
    sent.push(e.text)
    return { value: undefined }
  })
  on('process.read', () =>
    lines.length > 0
      ? { value: { stream: 'stdout', text: `${lines.shift()}\n` } }
      : hold
        ? new Promise(() => undefined) // the bridge stays open, saying nothing more
        : { value: { exit: { code: 0 } } },
  )
  on('prompt.submit', (_: any, e: any) => {
    submitted.push(e)
    return { text: e.text }
  })
}

test('the pane offers live listening, a voice command and the three modes', async ($, on) => {
  engine(on, [], [], [])
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })

  expect((await ui.find({ type: 'Button', key: 'live' }))?.text).toContain('라이브 켜기')
  expect((await ui.find({ type: 'Button', key: 'once' }))?.text).toContain('음성 명령')
  expect((await ui.find({ type: 'Button', key: 'mode-dry' }))?.text).toContain('● 미리보기')
  expect((await ui.find({ type: 'Button', key: 'mode-guide' }))?.text).toContain('안내')
  expect((await ui.find({ type: 'Button', key: 'mode-background' }))?.text).toContain('백그라운드')
  await ui.unmount()
})

test('turning live on starts the bridge and sends what it hears to Claude as the user', async ($, on) => {
  const sent: string[] = []
  const submitted: any[] = []
  engine(on, ['{"event":"state","state":"live"}', '{"event":"heard","text":"메모장 열어줘"}'], sent, submitted)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })

  await ui.press({ key: 'live' })
  await settle()

  expect(sent).toContain('live on\n')
  expect(submitted.map(s => s.text)).toContain('메모장 열어줘')
  expect(sent).toContain('say 네.\n') // heard at once, before Claude answers
  expect(submitted[0]?.origin?.asUser).toBe(true)
  expect((await ui.find({ type: 'Text', text: /메모장 열어줘/ }))?.text).toContain('메모장 열어줘')
  await ui.unmount()
})


test('the pane says what this PC still needs', async ($, on) => {
  engine(on, [], [], [])
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  let line: any
  for (let i = 0; i < 200 && !line; i++) {
    await settle()
    line = await ui.find({ type: 'Text', text: /준비 7\/8/ })
  }
  expect(line?.text).toContain('마이크를 연결하세요')
  await ui.unmount()
})


test('the pane runs no Python until the person picks one', async ($, on) => {
  engine(on, [], [], [], false)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect((await ui.find({ type: 'Button', key: 'py-venv' }))?.text).toContain('.venv')
  await ui.press({ key: 'py-system' })
  for (let i = 0; i < 100; i++) await settle()
  expect(await ui.find({ type: 'Button', key: 'py-venv' })).toBeUndefined()
  await ui.unmount()
})


test('buttons beside the prompt: voice opens a popup and listens for one request', async ($, on) => {
  const sent: string[] = []
  const submitted: any[] = []
  const opened: any[] = []
  const closed: any[] = []
  engine(on, ['{"event":"state","state":"listening"}', '{"event":"heard","text":"계산기 열어줘"}'], sent, submitted, true, opened)
  on('ui.close', (_: any, e: any) => {
    closed.push(e)
    return { value: undefined }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const bar: any = await $.ui.mount({ plugin: 'triple', component: 'BesidePrompt', props: { maxColumns: 30 }, surface: 'desktop' } as any)

  expect(await bar.find({ type: 'Client', key: 'triple-beside' })).toBeDefined()
  await bar.pointer({ type: 'down', x: 1, y: 0, button: 'left' }) // the first mark, 🎤
  for (let i = 0; i < 200 && submitted.length === 0; i++) await settle()

  const popup = opened.find(o => o.id === 'triple-voice')
  expect(popup?.focus).toBe(true)
  expect(popup?.closeOnEscape).toBe(true)
  expect(sent).toContain('once\n')
  expect(submitted.map(s => s.text)).toContain('계산기 열어줘')
  await bar.unmount()
})

test('the popup shows what was heard', async ($, on) => {
  engine(on, ['{"event":"heard","text":"메모장 열어줘"}'], [], [])
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const bar: any = await $.ui.mount({ plugin: 'triple', component: 'BesidePrompt', props: { maxColumns: 30 }, surface: 'desktop' } as any)
  await bar.post({ press: 'voice' })
  const pop = await $.ui.mount({ ...PANE, requestId: 'triple-voice', surface: 'desktop' })
  let line: any
  for (let i = 0; i < 200 && !line; i++) {
    await settle()
    line = await pop.find({ type: 'Text', text: /메모장 열어줘/ })
  }
  expect(line?.text).toContain('메모장 열어줘')
  await pop.unmount()
  await bar.unmount()
})

test('a narrow gutter leaves the buttons out', async ($, on) => {
  engine(on, [], [], [])
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const bar: any = await $.ui.mount({ plugin: 'triple', component: 'BesidePrompt', props: { maxColumns: 2 }, surface: 'desktop' } as any)
  expect(await bar.find({ type: 'Client', key: 'triple-beside' })).toBeUndefined()
  await bar.unmount()
})

test('the live mark turns listening on, and a band above the prompt says so with a way to stop', async ($, on) => {
  const sent: string[] = []
  engine(on, ['{"event":"ready"}'], sent, [], true, [], true)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const bar: any = await $.ui.mount({ plugin: 'triple', component: 'BesidePrompt', props: { maxColumns: 30 }, surface: 'desktop' } as any)
  await bar.pointer({ type: 'down', x: 4, y: 0, button: 'left' }) // the second mark, ○
  for (let i = 0; i < 50 && !sent.includes('live on\n'); i++) await settle()
  expect(sent).toContain('live on\n')
  const band = await $.ui.mount({
    plugin: 'triple', component: 'AbovePrompt', surface: 'desktop',
    props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 60 },
  } as any)
  await band.press({ key: 'band-off' })
  expect(sent).toContain('live off\n')
  await band.unmount()
  await bar.unmount()
})


test('⚡ in the pane: Claude answers on Haiku thinking little, and Triple is told to hurry', async ($, on) => {
  const sent: string[] = []
  runs.length = 0
  engine(on, [], sent, [])
  const steps: any[] = []
  on('turn.step', async function* (_: any, e: any) {
    steps.push(e)
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null } as any
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'fast' })
  for (let i = 0; i < 50 && !runs.some(r => r.join(' ').includes('write_fast(True)')); i++) await settle()
  expect(runs.some(r => r.join(' ').includes('write_fast(True)'))).toBe(true)
  expect((await ui.find({ type: 'Text', text: /⚡ 가장 빠르게/ }))?.text).toContain('⚡')

  const main = $.turn.step({ turnId: 't1', index: 0, model: 'claude-opus-5-5', effort: 'high', messageCount: 2 } as any)
  for await (const _ of main) { /* drain */ }
  await main.result
  const sub = $.turn.step({ turnId: 't2', index: 0, model: 'claude-opus-5-5', effort: 'high', messageCount: 2, agentId: 'a1' } as any)
  for await (const _ of sub) { /* drain */ }
  await sub.result
  expect(steps[0].model).toBe('haiku')
  expect(steps[0].effort).toBe('low')
  expect(steps[1].model).toBe('claude-opus-5-5') // a subagent keeps its own

  await ui.press({ key: 'fast' })
  for (let i = 0; i < 50 && !runs.some(r => r.join(' ').includes('write_fast(False)')); i++) await settle()
  const again = $.turn.step({ turnId: 't3', index: 0, model: 'claude-opus-5-5', effort: 'high', messageCount: 2 } as any)
  for await (const _ of again) { /* drain */ }
  await again.result
  expect(steps[2].model).toBe('claude-opus-5-5')
  await ui.unmount()
})

test('the ⚡ mark beside the prompt switches it, and the bridge is told when it starts', async ($, on) => {
  const sent: string[] = []
  opens.length = 0
  engine(on, [], sent, [], true, [], true)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const bar: any = await $.ui.mount({ plugin: 'triple', component: 'BesidePrompt', props: { maxColumns: 30 }, surface: 'desktop' } as any)
  await bar.pointer({ type: 'down', x: 7, y: 0, button: 'left' }) // the third mark, ⚡
  await bar.pointer({ type: 'down', x: 4, y: 0, button: 'left' }) // then live on: the bridge starts
  for (let i = 0; i < 50 && !sent.includes('live on\n'); i++) await settle()
  expect(opens[0]).not.toContain('--fastest')
  expect(sent.indexOf('fast on\n')).toBeGreaterThanOrEqual(0)
  expect(sent.indexOf('fast on\n')).toBeLessThan(sent.indexOf('live on\n'))
  await bar.unmount()
})

test('a site opened mid-sentence shows in the history', async ($, on) => {
  engine(on, ['{"event":"opened","name":"이메일","dry":false}'], [], [], true, [], false)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'live' })
  let line: any
  for (let i = 0; i < 100 && !line; i++) {
    await settle()
    line = await ui.find({ type: 'Text', text: /이메일 열기/ })
  }
  expect(line?.text).toContain('이메일 열기')
  await ui.unmount()
})

test('/triple says so when the pane cannot be drawn', async ($, on) => {
  engine(on, [], [], [], true, [], false, false)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const r: any = await $.command.run({ command: 'triple', args: '' } as any)
  expect(r.text).toContain('자리가 없어요')
  expect(r.text).toContain('/triple-voice')
})

test('/triple-voice does not claim to listen without Python, and /triple-python chooses one', async ($, on) => {
  const sent: string[] = []
  let installed = false
  runFor = () => (installed ? undefined : { value: { exitCode: 1, stderr: '', stdout: '' } })
  engine(on, [], sent, [], false, [], true) // the bridge stays open, as a real one does
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const none: any = await $.command.run({ command: 'triple-voice', args: '' } as any)
  expect(none.text).toContain('찾지 못했어요')
  expect(sent).toEqual([])
  installed = true
  const set: any = await $.command.run({ command: 'triple-python', args: '' } as any)
  runFor = undefined
  expect(set.text).toContain('설치된 Python')
  const ok: any = await $.command.run({ command: 'triple-voice', args: '' } as any)
  expect(ok.text).toContain('듣고 있어요')
})

test('/triple-python says which Python lacks Triple', async ($, on) => {
  engine(on, [], [], [], false, [], true, true, 1) // Python runs, but `import triple` fails
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const v: any = await $.command.run({ command: 'triple-python', args: 'venv' } as any)
  expect(v.text).toContain('.venv')
  const sys: any = await $.command.run({ command: 'triple-python', args: '' } as any)
  expect(sys.text).toContain('py -3')
})

test('설치된 Python finds the Python the MSI installed, through TRIPLE_PYTHON', async ($, on) => {
  const MSI = 'C:\\Program Files\\Triple\\python\\python.exe'
  runFor = (argv: string[]) => {
    if (argv[0] === 'cmd') return { value: { exitCode: 0, stderr: '', stdout: `${MSI}\r\n` } }
    if (argv[0] === 'py') return { value: { exitCode: 1, stderr: 'No module named triple', stdout: '' } }
    return undefined
  }
  try {
    engine(on, [], [], [], false, [], true)
    await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
    const set: any = await $.command.run({ command: 'triple-python', args: '' } as any)
    expect(set.text).toContain('설치된 Python으로 Triple을 써요')
    await $.command.run({ command: 'triple-voice', args: '' } as any)
    await settle()
    expect(opens.some(argv => argv[0] === MSI)).toBe(true)
  } finally {
    runFor = undefined
  }
})

test('without TRIPLE_PYTHON, 설치된 Python is py -3', async ($, on) => {
  runFor = (argv: string[]) =>
    argv[0] === 'cmd' ? { value: { exitCode: 0, stderr: '', stdout: '%TRIPLE_PYTHON%\r\n' } } : undefined
  try {
    engine(on, [], [], [], false, [], true)
    await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
    await $.command.run({ command: 'triple-python', args: '' } as any)
    await $.command.run({ command: 'triple-voice', args: '' } as any)
    await settle()
    expect(opens.some(argv => argv[0] === 'py' && argv[1] === '-3')).toBe(true)
  } finally {
    runFor = undefined
  }
})

test('the pane says when the speech model is downloaded the first time', async ($, on) => {
  engine(on, ['{"event":"note","message":"음성 모델을 처음 받는 중이에요 (약 460MB, 처음 한 번만, 1~2분)…"}'], [], [], true, [], false)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'live' })
  let line: any
  for (let i = 0; i < 100 && !line; i++) {
    await settle()
    line = await ui.find({ type: 'Text', text: /음성 모델을 처음 받는 중/ })
  }
  expect(line?.text).toContain('460MB')
  await ui.unmount()
})

test('설정 opens the settings file through Triple', async ($, on) => {
  runs.length = 0
  engine(on, [], [], [], true, [], false)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'settings' })
  await settle()
  expect(runs.some(argv => argv.includes('triple') && argv.includes('config') && argv[argv.length - 1] === '--detach')).toBe(true)
  await ui.unmount()
})

const VENV = 'D:\\내 작업\\triple\\.venv\\Scripts\\python.exe'
const GONE = 'C:\\old\\.venv\\Scripts\\python.exe'
const ok = (stdout = '') => ({ value: { exitCode: 0, stderr: '', stdout } })
const no = { value: { exitCode: 1, stderr: '', stdout: '' } }

test('/triple finds the .venv that ran Triple before, in any folder, without asking', async ($, on) => {
  runFor = argv => {
    if (argv[0] === 'cmd') return argv[3]?.includes('python.txt') ? ok(`${GONE}\r\n${VENV}\r\nnot a path\r\n`) : ok('%TRIPLE_PYTHON%')
    if (argv[0] === GONE || argv[0] === 'py') return no
    return undefined
  }
  try {
    engine(on, [], [], [], false, [], true)
    await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
    const from = runs.length
    const r: any = await $.command.run({ command: 'triple', args: '' } as any)
    expect(r.text).toContain(VENV)
    expect(runs.slice(from).some(argv => argv[0] === 'not a path')).toBe(false)
    const v: any = await $.command.run({ command: 'triple-voice', args: '' } as any)
    expect(v.text).toContain('듣고 있어요')
    await settle()
    expect(opens[opens.length - 1]?.[0]).toBe(VENV)
  } finally {
    runFor = undefined
  }
})

test('/triple looks again when the remembered Python is gone', async ($, on) => {
  runFor = argv => {
    if (argv[0] === 'py') return no // remembered by the engine, but Triple is no longer there
    if (argv[0] === 'cmd') return argv[3]?.includes('python.txt') ? ok(`${VENV}\n`) : no
    return undefined
  }
  try {
    engine(on, [], [], [])
    await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
    const r: any = await $.command.run({ command: 'triple', args: '' } as any)
    expect(r.text).toContain(VENV)
  } finally {
    runFor = undefined
  }
})

test('/triple says so in a cloud session, and when Triple is not installed', async ($, on) => {
  let cloud = true
  runFor = argv => (argv[0] === 'uname' && cloud ? ok('Linux\n') : no)
  try {
    engine(on, [], [], [], false)
    await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
    expect(((await $.command.run({ command: 'triple', args: '' } as any)) as any).text).toContain('클라우드')
    expect(((await $.command.run({ command: 'triple-live', args: '' } as any)) as any).text).toContain('클라우드')
    cloud = false
    expect(((await $.command.run({ command: 'triple', args: '' } as any)) as any).text).toContain('찾지 못했어요')
  } finally {
    runFor = undefined
  }
})

test('설정 says why it did not open, and opens the file of a Triple too old for the window', async ($, on) => {
  let answer = { exitCode: 2, stdout: '', stderr: 'usage: triple\r\ntriple: error: unrecognized arguments: --detach\r\n' }
  runFor = argv => (argv.includes('--detach') ? { value: answer } : undefined)
  try {
    engine(on, [], [], [])
    await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
    const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
    const press = async () => {
      await ui.press({ key: 'settings' })
      for (let i = 0; i < 100; i++) await settle()
    }
    await press()
    expect(runs[runs.length - 1]?.slice(-1)).toEqual(['config'])
    expect(await ui.find({ type: 'Text', text: /옛 버전/ } as any)).toBeDefined()
    answer = { exitCode: 1, stdout: '', stderr: 'Traceback\nValueError: config.toml: line 3\n' }
    await press()
    expect(await ui.find({ type: 'Text', text: /config.toml: line 3/ } as any)).toBeDefined()
    await ui.unmount()
  } finally {
    runFor = undefined
  }
})

test('an old Triple or an old plugin is named in the pane and in /triple, with the download page', async ($, on) => {
  let version = '0.3.0'
  runFor = argv => (argv.some(a => a.includes('__version__')) ? ok(`${version}\r\n`) : undefined)
  try {
    engine(on, [], [], [])
    await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
    const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
    const line = async (text: RegExp) => {
      for (let i = 0; i < 200; i++) {
        await settle()
        const found = await ui.find({ type: 'Text', text } as any)
        if (found) return found
      }
    }
    expect((await line(/트리플 0\.3\.0/))?.text).toContain('새 트리플을 설치하세요')
    await ui.press({ key: 'update' })
    for (let i = 0; i < 50; i++) await settle()
    expect(runs[runs.length - 1]?.slice(-1)[0]).toContain('releases/latest')
    expect(((await $.command.run({ command: 'triple', args: '' } as any)) as any).text).toContain('releases/latest')
    version = '9.0.0'
    await ui.press({ key: 'settings' }) // any press; then Triple is looked for again
    await $.command.run({ command: 'triple-python', args: '' } as any)
    expect((await line(/트리플 9\.0\.0/))?.text).toContain('플러그인이 옛 버전')
    expect(await ui.find({ type: 'Button', key: 'update' })).toBeUndefined()
    await ui.unmount()
  } finally {
    runFor = undefined
  }
})
