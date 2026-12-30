import { AnimatePresence, motion } from 'motion/react'
import { useRef, useState } from 'react'
import { type Script, useStage } from '../engine/agent.ts'
import { Dots } from '../triple/Dots.tsx'
import { Icon } from '../triple/Windows.tsx'

const PADS = ['날짜 넣기', '합계 내기', '도장 찍기', 'PDF로 바꾸기', '폴더에 넣기'] as const
type Pad = (typeof PADS)[number]
const SAMPLE: Pad[] = ['날짜 넣기', '합계 내기', '도장 찍기']
const today = () => new Date().toLocaleDateString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric' })
const land = { type: 'spring', stiffness: 420, damping: 24 } as const

/** Shown once, done again: what the visitor presses is what Triple then presses. */
export function Learn() {
  const [steps, setSteps] = useState<Pad[]>(SAMPLE)
  const [did, setDid] = useState<Pad[]>([])
  const [at, setAt] = useState(-1)
  const [who, setWho] = useState<'example' | 'me' | 'triple' | 'done'>('example')
  const pads = useRef(new Map<Pad, HTMLButtonElement>())

  const replay = (list: Pad[]): Script => async (a) => {
    setWho('triple')
    setDid([])
    a.say('working', '배운 대로 하는 중')
    await a.wait(700)
    for (const [i, p] of list.entries()) {
      setAt(i)
      await a.press(pads.current.get(p) ?? null, [0.88, 0.86])
      setDid((d) => [...d, p])
      await a.wait(420)
    }
    setAt(list.length)
    a.say('done', '배운 일을 마쳤어요')
    await a.wait(500)
    a.leave()
    setWho('done')
  }
  const { ref, play } = useStage<HTMLElement>('learn', 'working', async (a) => { setSteps(SAMPLE); await replay(SAMPLE)(a) })

  const press = (p: Pad) => {
    const mine = who === 'me' ? steps : []
    if (mine.length >= 6) return
    const list = [...mine, p]
    setSteps(list)
    setDid(list)
    setAt(-1)
    setWho('me')
    play(async (a) => { a.say('listening', '하시는 걸 보고 있어요') })
  }
  const has = (p: Pad) => did.includes(p)

  return (
    <section className="learn" ref={ref}>
      <div className="learn-words">
        <h2>한 번 보여주면 따라 해요</h2>
        <p>“트리플, 보여줄게 배워” 하고 한 번만 해보세요. 다음부터는 이름만 불러도 똑같이 합니다.</p>
        <div className="pads" role="group" aria-label="거래명세서에 할 일">
          {PADS.map((p) => (
            <button key={p} ref={(e) => { if (e) pads.current.set(p, e) }} onClick={() => press(p)}>{p}</button>
          ))}
        </div>
        <div className="steps">
          <p>{who === 'me' ? '내가 보여준 순서' : who === 'done' ? '똑같이 했어요' : who === 'triple' ? '트리플이 따라 하는 중' : '이렇게 한 번 보여주면'}</p>
          <ol>
            {steps.map((p, i) => <motion.li key={i + p} initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className={i === at ? 'on' : i < at ? 'was' : ''}>{p}</motion.li>)}
          </ol>
          {who === 'me' && <button className="solid" onClick={() => play(replay(steps))}><Dots size={18} />따라 해 봐</button>}
          {who === 'done' && <span className="steps-hint">이번에는 위 버튼을 직접 눌러서 가르쳐 보세요.</span>}
        </div>
      </div>

      <div className="learn-stage" aria-hidden="true">
        <motion.div className="slip" initial={false} animate={has('폴더에 넣기') ? { y: '-6%', scale: 0.68, rotate: -5 } : { y: '0%', scale: 1, rotate: -1.5 }} transition={{ type: 'spring', stiffness: 170, damping: 19 }}>
          <h3>거래명세서</h3>
          <div className="slip-date"><span>날짜</span><AnimatePresence>{has('날짜 넣기') && <motion.b initial={{ clipPath: 'inset(0 100% 0 0)' }} animate={{ clipPath: 'inset(0 0% 0 0)' }} transition={{ duration: 0.35 }}>{today()}</motion.b>}</AnimatePresence></div>
          <table><tbody>
            <tr><td>복사 용지</td><td>12</td><td>54,000</td></tr>
            <tr><td>토너</td><td>2</td><td>138,000</td></tr>
            <tr><td>포스트잇</td><td>20</td><td>26,000</td></tr>
          </tbody></table>
          <div className="slip-sum"><span>합계</span>{has('합계 내기') && <motion.b initial={{ scale: 1.7, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={land}>218,000원</motion.b>}</div>
          <AnimatePresence>{has('도장 찍기') && <motion.svg className="stamp" viewBox="0 0 100 100" initial={{ scale: 2.6, opacity: 0, rotate: 12 }} animate={{ scale: 1, opacity: 1, rotate: -11 }} transition={land}><circle cx="50" cy="50" r="42" /><text x="50" y="62" textAnchor="middle">확인</text></motion.svg>}</AnimatePresence>
          <AnimatePresence>{has('PDF로 바꾸기') && <motion.b className="pdf" initial={{ x: 60, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 60, opacity: 0 }} transition={land}>PDF</motion.b>}</AnimatePresence>
        </motion.div>
        <motion.div className="slip-folder" initial={false} animate={{ y: has('폴더에 넣기') ? '0%' : '115%' }} transition={{ type: 'spring', stiffness: 200, damping: 22 }}><Icon name="files" /></motion.div>
      </div>
    </section>
  )
}
