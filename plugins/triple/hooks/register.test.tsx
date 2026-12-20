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

function engine(on: any, script: string[], sent: string[], submitted: any[]) {
  // The engine beneath the plugin: Triple's Python is found, the bridge is opened and says `script`.
  const lines = [...script]
  on('command.register', (_: any, e: any) => ({ value: { command: e.name } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PROJECT_DIR: 'C:\\triple' } }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '', stderr: '' } }))
  on('process.open', () => ({ value: { token: 'bridge-1' } }))
  on('process.send', (_: any, e: any) => {
    sent.push(e.text)
    return { value: undefined }
  })
  on('process.read', () =>
    lines.length > 0
      ? { value: { stream: 'stdout', text: `${lines.shift()}\n` } }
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
  await new Promise(r => setTimeout(r, 50))

  expect(sent).toContain('live on\n')
  expect(submitted.map(s => s.text)).toContain('메모장 열어줘')
  expect(submitted[0]?.origin?.asUser).toBe(true)
  expect((await ui.find({ type: 'Text', text: /메모장 열어줘/ }))?.text).toContain('메모장 열어줘')
  await ui.unmount()
})
