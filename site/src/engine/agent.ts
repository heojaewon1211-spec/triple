import { useCallback, useEffect, useRef, useSyncExternalStore } from 'react'
import { STATE, type State } from '../triple/state.ts'

/**
 * One Triple for the whole page. The part of the page in the middle of the screen is its stage and runs a script:
 * fly there, press this, type that. A new stage, the visitor, or Esc twice ends the script at its next step.
 */

type Now = { state: State; text: string; stopped: boolean; stage: string }
let now: Now = { state: 'listening', text: '', stopped: false, stage: '' }
const readers = new Set<() => void>()
const tell = (part: Partial<Now>) => {
  now = { ...now, ...part }
  readers.forEach((f) => f())
}
export const useAgent = () => useSyncExternalStore((f) => (readers.add(f), () => readers.delete(f)), () => now)

/** Where the three dots are going; <Cursor> draws them there, also while the page scrolls. */
export const flight = { to: null as Element | null, at: [0.5, 0.5] as [number, number], word: '', began: 0, lasts: 0, hollow: false, wait: 0 }

export const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** The colour of the whole page is what Triple is doing. */
export const ground = (state: State) => document.documentElement.style.setProperty('--now', STATE[state].color)

export type Actor = {
  wait(ms: number): Promise<void>
  say(state: State, text: string): void
  fly(to: Element | null, word?: string, at?: [number, number]): Promise<void>
  press(to: Element | null, at?: [number, number]): Promise<void>
  leave(): void
}
export type Script = (a: Actor) => Promise<void>

const OVER = Symbol('over')

function actor(signal: AbortSignal): Actor {
  const wait = (ms: number) =>
    new Promise<void>((go, no) => {
      if (signal.aborted) return no(OVER)
      const end = () => (clearTimeout(id), no(OVER))
      const id = setTimeout(() => (signal.removeEventListener('abort', end), go()), ms)
      signal.addEventListener('abort', end, { once: true })
    })
  const fly: Actor['fly'] = async (to, word = '', at = [0.5, 0.5]) => {
    if (signal.aborted) throw OVER
    if (!to) return
    Object.assign(flight, { to, at, word, began: performance.now(), lasts: calm() ? 1 : 520, hollow: now.state === 'dry', wait: 0 })
    await wait(flight.lasts)
  }
  return {
    wait,
    fly,
    say: (state, text) => { if (!signal.aborted) tell({ state, text }) },
    async press(to, at) {
      await fly(to, '클릭', at)
      await wait(90)
      if (!calm()) to?.animate([{ scale: 1 }, { scale: 0.93, offset: 0.35 }, { scale: 1 }], { duration: 260, easing: 'ease-out' })
      await wait(120)
    },
    leave: () => { flight.to = null },
  }
}

// stages ------------------------------------------------------------------------------------------------------
type Stage = { id: string; el: HTMLElement; base: State; script?: Script }
const stages: Stage[] = []
let running: AbortController | null = null

function run(script?: Script) {
  running?.abort()
  running = null
  flight.to = null
  if (!script) return
  const mine = (running = new AbortController())
  script(actor(mine.signal)).catch((e) => { if (e !== OVER) throw e })
}

function enter(stage: Stage) {
  tell({ stage: stage.id, state: now.stopped ? 'stopped' : stage.base, text: now.stopped ? '모두 멈췄어요' : '' })
  ground(stage.base)
  run(now.stopped || calm() ? undefined : stage.script)
}

function look() {
  const mid = innerHeight / 2
  let best: Stage | undefined, near = Infinity
  for (const s of stages) {
    const r = s.el.getBoundingClientRect()
    const d = Math.max(0, r.top - mid, mid - r.bottom)
    if (d < near) [best, near] = [s, d]
  }
  if (best && best.id !== now.stage) enter(best)
}

let asked = false
const lookSoon = () => {
  if (asked) return
  asked = true
  requestAnimationFrame(() => { asked = false; look() })
}

export const stopAll = () => { run(); tell({ stopped: true, state: 'stopped', text: '모두 멈췄어요' }) }
export const goOn = () => {
  tell({ stopped: false })
  const s = stages.find((x) => x.id === now.stage)
  if (s) enter(s)
}

/** Makes an element a stage. `play` runs something else on it because the visitor asked. */
export function useStage<T extends HTMLElement>(id: string, base: State, script?: Script) {
  const ref = useRef<T>(null)
  const latest = useRef(script)
  useEffect(() => { latest.current = script })
  useEffect(() => {
    const stage: Stage = { id, el: ref.current!, base, script: script && ((a) => latest.current!(a)) }
    stages.push(stage)
    lookSoon()
    return () => { stages.splice(stages.indexOf(stage), 1); if (now.stage === id) { run(); now = { ...now, stage: '' } } }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a stage is the same one as long as its id is
  }, [id, base])
  const play = useCallback((s: Script) => {
    tell({ stopped: false, stage: id })
    ground(base)
    run(s)
  }, [id, base])
  return { ref, play }
}

let started = false
export function start() {
  if (started) return
  started = true
  addEventListener('scroll', lookSoon, { passive: true })
  addEventListener('resize', lookSoon)
  let last = 0
  addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || e.repeat) return
    if (e.timeStamp - last < 1000 && !now.stopped) stopAll()
    last = e.timeStamp
  })
}
