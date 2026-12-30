import { motion } from 'motion/react'
import { useRef, useState } from 'react'
import { type Actor, type Script, ground, useStage } from '../engine/agent.ts'
import { strokes } from '../lib/hangul.ts'
import type { State } from '../triple/state.ts'
import { Arrow, Win } from '../triple/Windows.tsx'

type Mode = '미리보기' | '실행' | '백그라운드' | '안내'
const MODES: Record<Mode, { state: State; about: string }> = {
  미리보기: { state: 'dry', about: '어디를 누를지 화면에 그려서 보여주기만 해요. 실제로는 아무것도 누르지 않으니, 처음에는 이걸로 시작하세요.' },
  실행: { state: 'working', about: '진짜 마우스와 키보드로 합니다. 무엇을 하는 중인지는 화면 위 막대에 계속 나와요.' },
  백그라운드: { state: 'working', about: '내 마우스는 그대로 두고 버튼만 눌러요. 나는 옆에서 하던 일을 계속하면 됩니다.' },
  안내: { state: 'guide', about: '대신 해주지 않고 가르쳐 줘요. 어디를 눌러야 하는지 표시하고 설명합니다.' },
}
const NAMES = Object.keys(MODES) as Mode[]
const MEMO = '회의 메모\n다음 주까지 초안 쓰기\n'

type Desk = { night: boolean; applied: boolean; ghost: 0 | 1 | 2; show: boolean; result: string; memo: string; hand: boolean }
const CLEAR: Desk = { night: false, applied: false, ghost: 0, show: false, result: '', memo: MEMO, hand: false }

export function Modes() {
  const [mode, setMode] = useState<Mode>('미리보기')
  const [d, setD] = useState(CLEAR)
  const sw = useRef<HTMLSpanElement>(null)
  const ok = useRef<HTMLSpanElement>(null)
  const put = (part: Partial<Desk>) => setD((x) => ({ ...x, ...part }))

  const act = async (a: Actor, m: Mode) => {
    setMode(m)
    setD(CLEAR)
    ground(MODES[m].state)
    a.say(MODES[m].state, '“야간 모드 켜줘”')
    await a.wait(700)
    if (m === '미리보기') {
      await a.fly(sw.current, '클릭')
      put({ ghost: 1 })
      await a.wait(1000)
      await a.fly(ok.current, '클릭')
      put({ ghost: 2 })
      await a.wait(1000)
      a.leave()
      put({ result: '미리보기라서 실제로는 아무것도 하지 않았어요.' })
    } else if (m === '실행') {
      await a.press(sw.current)
      put({ night: true })
      await a.wait(650)
      await a.press(ok.current)
      put({ applied: true })
      a.say('done', '야간 모드를 켰어요')
      await a.wait(700)
      a.leave()
      put({ result: '야간 모드를 켰어요.' })
    } else if (m === '백그라운드') {
      put({ hand: true })
      const typing = strokes('민수에게 자료 부탁하기')
      for (const [i, s] of typing.entries()) {
        put({ memo: MEMO + s, ...(i === 6 ? { night: true } : i === 15 ? { applied: true } : {}) })
        await a.wait(110)
      }
      a.say('done', '야간 모드를 켰어요')
      put({ result: '야간 모드를 켰어요. 쓰던 메모도 그대로예요.' })
    } else {
      put({ show: true })
      a.say('guide', '야간 모드 위치를 가리키는 중')
      await a.wait(1200)
      put({ result: '여기를 직접 눌러 보세요.' })
    }
  }

  const tour: Script = async (a) => {
    for (;;) for (const m of NAMES) { await act(a, m); await a.wait(3200) }
  }
  const { ref, play } = useStage<HTMLElement>('modes', 'dry', tour)
  const pick = (m: Mode) => play((a) => act(a, m))

  return (
    <section className="modes" ref={ref}>
      <h2>얼마나 맡길지는 내가 골라요</h2>
      <div className="modes-names" role="group" aria-label="조작 방식">
        {NAMES.map((m) => <button key={m} aria-pressed={m === mode} onClick={() => pick(m)}>{m}</button>)}
      </div>
      <div className="modes-stage">
        <div className="modes-about" aria-live="polite">
          <p>{MODES[mode].about}</p>
          <p className="modes-result">
            {d.result}
            {mode === '미리보기' && d.result && <button className="solid" onClick={() => pick('실행')}>실제로 하기</button>}
          </p>
        </div>
        <div className={'modes-desk' + (d.applied ? ' night' : '')} aria-hidden="true">
          <Win title="설정" className="settings">
            <div className="settings-in">
              <nav><span>시스템</span><span className="on">디스플레이</span><span>소리</span><span>알림</span><span>전원</span></nav>
              <div>
                <h3>디스플레이</h3>
                <div className="line"><span>밝기</span><i className="range" /></div>
                <div className="line"><span>야간 모드</span>
                  <span ref={sw} className={'switch' + (d.night ? ' on' : '') + (d.ghost >= 1 ? ' ghost' : '') + (d.show ? ' yours' : '')}
                    onClick={mode === '안내' && d.show ? () => play(async (a) => { ground('guide'); a.say('done', '야간 모드를 직접 켰어요'); put({ night: true, applied: true, show: false, result: '직접 켰어요. 다음에는 묻지 않아도 되겠네요.' }) }) : undefined} />
                </div>
                <div className="line"><span>배율</span><em>125%</em></div>
                <span ref={ok} className={'apply' + (d.ghost >= 2 ? ' ghost' : '')}>적용</span>
                {d.show && (
                  <div className="point">
                    <svg viewBox="0 0 120 66"><motion.rect x="4" y="4" width="112" height="58" rx="14" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.6, ease: 'easeInOut' }} /></svg>
                    <motion.b initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', stiffness: 500, damping: 22, delay: 0.5 }}>여기서 야간 모드를 켤 수 있어요</motion.b>
                  </div>
                )}
              </div>
            </div>
          </Win>
          <Win title="메모" className="memo"><pre>{d.memo}<i /></pre></Win>
          {d.hand && <Arrow className="modes-hand" />}
        </div>
      </div>
    </section>
  )
}
