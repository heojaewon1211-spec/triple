import { AnimatePresence, motion } from 'motion/react'
import { type PointerEvent, useRef, useState } from 'react'
import { type Script, calm, flight, ground, useAgent, useStage } from '../engine/agent.ts'
import { strokes } from '../lib/hangul.ts'
import { Card } from '../triple/Card.tsx'
import { Mark } from '../triple/Mark.tsx'
import { Win } from '../triple/Windows.tsx'

const LETTER = '민수님, 안녕하세요.\n목요일 회의를 오후 3시로 옮기려고 해요.\n장소는 그대로 2층 회의실이고,\n자료는 전날 저녁까지 보내드릴게요.\n괜찮으신지 편하게 알려주세요.'

/** Triple writes; whoever moves the mouse over it has it at once, and Triple goes on two seconds after they stop. */
export function Yield() {
  const [text, setText] = useState('')
  const [held, setHeld] = useState(false)
  const touched = useRef(-1e9)
  const { stopped } = useAgent()
  const rest = useRef<HTMLSpanElement>(null)

  const { ref } = useStage<HTMLElement>('yield', 'working', async (a) => {
    const keys = strokes(LETTER)
    const writing = async () => {
      ground('working')
      a.say('working', '메모장에 입력')
      await a.fly(rest.current, '입력')
    }
    touched.current = -1e9
    setHeld(false)
    for (;;) {
      setText('')
      await writing()
      for (const s of keys) {
        if (performance.now() - touched.current < 2000) {
          setHeld(true)
          ground('paused')
          a.say('paused', '손을 떼면 2초 뒤 이어서 해요')
          a.fly(rest.current).catch(() => {})
          let gone = 0
          while ((gone = performance.now() - touched.current) < 2000) {
            flight.wait = gone > 180 ? gone / 2000 : 0
            await a.wait(30)
          }
          flight.wait = 0
          setHeld(false)
          await writing()
        }
        setText(s)
        await a.wait(s.endsWith('\n') ? 240 : 58)
      }
      a.say('done', '다 적었어요')
      await a.wait(3500)
    }
  })

  const mine = (e: PointerEvent) => {
    if (e.type === 'pointermove' && Math.abs(e.movementX) + Math.abs(e.movementY) < 2) return
    touched.current = performance.now()
  }

  return (
    <section className="yield" ref={ref} onPointerMove={mine} onPointerDown={mine}>
      <h2>{held ? '네, 비켜드릴게요' : <><span className="with-mouse">마우스를 움직여 보세요</span><span className="with-hand">화면을 만져 보세요</span></>}</h2>
      <p className="yield-about">트리플이 일하는 중이라도 내가 손을 대면 그 자리에서 멈춥니다. 손을 떼면 2초 뒤에 이어서 해요.</p>
      <div className="yield-sheet">
        <Win title="제목 없음 - 메모장">
          <p>{text || (stopped || calm() ? LETTER : '')}<i className={held ? 'mine' : ''} /></p>
          <span ref={rest} className="yield-rest" />
        </Win>
      </div>
    </section>
  )
}

const TOTAL = 10

/** The card before something is sent, as 2.8.1 shows it, and the record of it afterwards. */
export function Ask() {
  const [left, setLeft] = useState(TOTAL)
  const [is, setIs] = useState<'asking' | 'sending' | 'sent' | 'no' | 'late' | 'before'>('before')
  const [at, setAt] = useState('')
  const send = useRef<HTMLSpanElement>(null)
  const { stopped } = useAgent()

  const ask: Script = async (a) => {
    setIs('before')
    setLeft(TOTAL)
    a.say('working', '민수에게 메일 쓰기')
    await a.wait(600)
    await a.fly(send.current, '클릭')
    await a.wait(260)
    a.leave()
    setIs('asking')
    a.say('paused', '확인을 기다리는 중')
    const from = performance.now()
    for (let gone = 0; gone < TOTAL; gone = (performance.now() - from) / 1000) {
      setLeft(TOTAL - gone)
      await a.wait(50)
    }
    setIs('late')
    a.say('stopped', '대답이 없어서 누르지 않았어요')
  }
  const { ref, play } = useStage<HTMLElement>('ask', 'paused', ask)

  const answer = (yes: boolean) =>
    play(async (a) => {
      if (!yes) {
        setIs('no')
        a.say('stopped', '보내지 않았어요')
        return
      }
      setIs('sending')
      a.say('working', '보내기')
      await a.press(send.current)
      setIs('sent')
      setAt(new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }))
      a.say('done', '메일을 보냈어요')
      await a.wait(500)
      a.leave()
    })

  return (
    <section className="ask-first" ref={ref}>
      <div className="ask-words">
        <h2>보내기 전에는 꼭 물어봐요</h2>
        <p>보내기, 결제, 삭제 앞에서는 카드가 먼저 나와요. 2.8.1부터는 누구에게 무엇이 가는지도 적혀 있어요. 10초 동안 대답이 없으면 누르지 않습니다.</p>
        <div className="ask-after" aria-live="polite">
          {is === 'sent' && <p>보냈어요. 무엇을 보냈는지는 나중에 물어봐도 됩니다. 이 PC의 기록을 보고 바로 대답해요.</p>}
          {is === 'no' && <p>취소했어요. 메일은 쓰던 그대로 있어요.</p>}
          {is === 'late' && <p>대답이 없어서 누르지 않았어요. 메일은 쓰던 그대로 있어요.</p>}
          {['sent', 'no', 'late'].includes(is) && <button className="solid" onClick={() => play(ask)}>다시 물어보기</button>}
          {is === 'before' && (stopped || calm()) && <button className="solid" onClick={() => play(ask)}>카드 보기</button>}
        </div>
      </div>
      <div className="ask-stage">
        <motion.div className="ask-mail" initial={false} animate={is === 'sent' ? { x: '70%', y: '-130%', rotate: 16, scale: 0.3 } : { x: 0, y: 0, rotate: 2, scale: 1 }} transition={is === 'sent' ? { duration: 0.7, ease: [0.5, 0, 0.8, 0.4] } : { type: 'spring', stiffness: 160, damping: 20 }}>
          <Win title="새 메일">
            <div className="mail-field"><span>받는 사람</span><b>민수</b></div>
            <div className="mail-field"><span>제목</span>회의 시간</div>
            <p className="mail-body">목요일 회의를 오후 3시로 옮기려고 해요. 괜찮으신지 알려주세요.</p>
            <div className="mail-foot"><span className="mail-send" ref={send}>보내기</span></div>
          </Win>
        </motion.div>
        {is === 'sent' && (
          <motion.div className="record" initial={{ x: '110%' }} animate={{ x: 0 }} transition={{ type: 'spring', stiffness: 220, damping: 24, delay: 0.75 }}>
            <strong><Mark /> Triple</strong>
            <em>오늘 뭐 보냈어?</em>
            <p>오늘 제가 보낸 건 1개예요. 버튼을 누른 기록이에요.</p>
            <p><b>{at}</b> 민수에게 제목 회의 시간 (메일)</p>
          </motion.div>
        )}
        <AnimatePresence>
          {is === 'asking' && (
            <motion.div className="ask-card" initial={{ y: '-60vh' }} animate={{ y: 0 }} exit={{ y: '-60vh' }} transition={{ type: 'spring', stiffness: 260, damping: 25 }}>
              <Card title="“보내기” 버튼을 누를까요?" rows={[['받는 사람', '민수'], ['제목', '회의 시간'], ['내용', '“목요일 회의를 오후 3시로…”']]} left={left} total={TOTAL} onAnswer={answer} />
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </section>
  )
}
