import { AnimatePresence, motion } from 'motion/react'
import { useRef, useState } from 'react'
import { type Actor, useStage } from '../engine/agent.ts'
import { Icon, Win } from '../triple/Windows.tsx'
import { Wallpaper } from '../triple/Wallpaper.tsx'

type Pc = { note: boolean; side: boolean; volume: number; flyout: boolean; dark: boolean; shots: number; back: boolean }
const FRESH: Pc = { note: false, side: false, volume: 72, flyout: false, dark: false, shots: 0, back: false }

const SAID: { say: string; done: string; does: (p: Pc) => Partial<Pc> }[] = [
  { say: '메모장 열어줘', done: '메모장 열었어요', does: () => ({ note: true, side: false }) },
  { say: '크롬이랑 메모장 나란히 놔줘', done: '나란히 놓았어요', does: () => ({ note: true, side: true }) },
  { say: '소리 30으로 해줘', done: '소리는 이제 30이에요', does: () => ({ volume: 30, flyout: true }) },
  { say: '다크 모드로 바꿔줘', done: '다크 모드로 바꿨어요', does: (p) => ({ dark: !p.dark }) },
  { say: '스크린샷 찍어줘', done: '사진 폴더에 저장하고 복사해 뒀어요', does: (p) => ({ shots: p.shots + 1 }) },
  { say: '방금 지운 파일 되돌려줘', done: '회의록.docx를 제자리에 돌려놨어요', does: () => ({ back: true }) },
]

const pop = { type: 'spring', stiffness: 420, damping: 30 } as const

export function Instant() {
  const [pc, setPc] = useState(FRESH)
  const [on, setOn] = useState(-1)
  const now = useRef(pc)
  const change = (part: Partial<Pc>) => { now.current = { ...now.current, ...part }; setPc(now.current) }

  const one = async (a: Actor, i: number) => {
    const s = SAID[i]
    setOn(i)
    change({ flyout: false, ...(i === 5 ? { back: false } : {}) })
    a.say('listening', `“${s.say}”`)
    await a.wait(520)
    change(s.does(now.current))
    a.say('done', s.done)
    await a.wait(2100)
    change({ flyout: false })
  }

  const { ref, play } = useStage<HTMLElement>('instant', 'listening', async (a) => {
    change(FRESH)
    await a.wait(500)
    for (;;) {
      for (let i = 0; i < SAID.length; i++) await one(a, i)
      await a.wait(900)
      change(FRESH)
      await a.wait(700)
    }
  })

  return (
    <section className="instant" ref={ref}>
      <div className="instant-words">
        <h2>쉬운 말은 바로 해요</h2>
        <p>이런 일은 Claude를 기다리지 않고 이 PC에서 끝냅니다. 하나 눌러 보세요.</p>
        <ul>
          {SAID.map((s, i) => (
            <li key={s.say}>
              <button className={i === on ? 'on' : ''} onClick={() => play((a) => one(a, i))}>{s.say}</button>
            </li>
          ))}
        </ul>
      </div>

      <div className={'pc' + (pc.dark ? ' dark' : '')} aria-hidden="true">
        <Wallpaper />
        <div className="pc-icons">
          <span><Icon name="photo" />사진{pc.shots > 0 && <motion.i key={pc.shots} initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ ...pop, delay: 0.75 }}>{pc.shots}</motion.i>}</span>
          <span><Icon name="bin" />휴지통</span>
          <motion.span
            initial={false}
            animate={pc.back ? { x: ['0%', '40%', '0%'], y: ['-100%', '-150%', '0%'], rotate: [0, 24, 0], opacity: 1, scale: [0.3, 1.1, 1] } : { x: '0%', y: '-100%', opacity: 0, scale: 0.3 }}
            transition={{ duration: pc.back ? 0.6 : 0, ease: 'easeOut' }}
          ><Icon name="doc" />회의록.docx</motion.span>
        </div>

        <motion.div
          className="pc-browser"
          initial={false}
          animate={pc.side ? { left: '1.5%', top: '3%', width: '48%', height: '84%' } : { left: '24%', top: '10%', width: '62%', height: '66%' }}
          transition={pop}
        >
          <Win title="새 탭 - Chrome">
            <div className="web"><b /><i /><i /><i /><u /><u /></div>
          </Win>
        </motion.div>

        <AnimatePresence>
          {pc.note && (
            <motion.div
              className="pc-note"
              initial={{ left: '40%', top: '60%', width: '50%', height: '56%', scale: 0.2, opacity: 0 }}
              animate={{ ...(pc.side ? { left: '50.5%', top: '3%', width: '48%', height: '84%' } : { left: '40%', top: '24%', width: '50%', height: '56%' }), scale: 1, opacity: 1 }}
              exit={{ scale: 0.2, opacity: 0, top: '60%' }}
              transition={pop}
            >
              <Win title="제목 없음 - 메모장"><p className="blink" /></Win>
            </motion.div>
          )}
        </AnimatePresence>

        <AnimatePresence>
          {pc.flyout && (
            <motion.div className="pc-sound" initial={{ y: '140%' }} animate={{ y: 0 }} exit={{ y: '140%' }} transition={pop}>
              <svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 4V5L8 9z" /><path className="line" d="M16 9a4 4 0 0 1 0 6" /></svg>
              <span><motion.i initial={{ width: '72%' }} animate={{ width: `${pc.volume}%` }} transition={{ delay: 0.18, duration: 0.45, ease: 'easeOut' }} /></span>
              {pc.volume}
            </motion.div>
          )}
        </AnimatePresence>

        {pc.shots > 0 && <motion.div key={pc.shots} className="pc-shot" initial={{ opacity: 1, scale: 1, x: 0, y: 0 }} animate={{ opacity: [1, 1, 1, 0], scale: [1, 0.3, 0.3, 0.04], x: ['0%', '0%', '0%', '-43%'], y: ['0%', '0%', '0%', '-38%'] }} transition={{ duration: 0.95, times: [0, 0.28, 0.6, 1], ease: 'easeInOut' }} />}

        <div className="pc-bar"><Icon name="files" /><Icon name="browser" /><Icon name="mail" /><Icon name="note" /></div>
      </div>
    </section>
  )
}
