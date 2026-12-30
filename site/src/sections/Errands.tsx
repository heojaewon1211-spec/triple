import { motion } from 'motion/react'
import { type ReactNode, useRef, useState } from 'react'
import { type Script, useStage } from '../engine/agent.ts'
import { Icon } from '../triple/Windows.tsx'

/** One thing to say, and what comes of it. It plays when it comes to the middle of the screen, and again when pressed. */
function Errand({ id, say, about, script, children }: { id: string; say: string; about: ReactNode; script: Script; children: ReactNode }) {
  const { ref, play } = useStage<HTMLDivElement>(id, 'done', script)
  return (
    <div className="errand" ref={ref}>
      <div>
        <h3><button onClick={() => play(script)}>“{say}”</button></h3>
        <p>{about}</p>
      </div>
      <div className={`errand-show ${id}`} aria-hidden="true">{children}</div>
    </div>
  )
}

const soft = { type: 'spring', stiffness: 260, damping: 24 } as const

function Files() {
  const [n, setN] = useState(0)
  const files = [['발표.pptx', 'PowerPoint'], ['보고서.docx', 'Word'], ['공문.hwpx', '한글'], ['매출.xlsx', 'Excel']] as const
  const script: Script = async (a) => {
    setN(0)
    a.say('listening', '“2025를 2026으로 바꿔줘”')
    await a.wait(700)
    a.say('working', '파일 4개를 고치는 중')
    for (let i = 1; i <= 4; i++) { setN(i); await a.wait(260) }
    await a.wait(500)
    a.say('done', '파일 4개를 고쳤어요')
  }
  return (
    <Errand id="files" say="이 파일들에서 2025를 2026으로 바꿔줘" about="PowerPoint, Word, 한글(hwpx), Excel 파일을 열지 않고 고쳐요. 고치기 전 파일은 옆에 남겨 둡니다." script={script}>
      {files.map(([name, kind], i) => (
        <motion.div key={name} className="sheet" initial={false} animate={{ y: n === i + 1 ? -16 : 0 }} transition={soft}>
          <small>{kind}</small>
          <span className="roll"><motion.span initial={false} animate={{ y: n > i ? '-50%' : '0%' }} transition={{ type: 'spring', stiffness: 190, damping: 17 }}><i>5</i><i>6</i></motion.span></span>
          <u /><u /><u />
          <b>{name}</b>
        </motion.div>
      ))}
    </Errand>
  )
}

function Phone() {
  const [open, setOpen] = useState(false)
  const tile = useRef<HTMLSpanElement>(null)
  const script: Script = async (a) => {
    setOpen(false)
    a.say('listening', '“폰에서 카톡 열어줘”')
    await a.wait(700)
    a.say('working', '휴대폰에서 누르는 중')
    await a.press(tile.current)
    setOpen(true)
    await a.wait(500)
    a.leave()
    a.say('done', '휴대폰에서 열었어요')
  }
  return (
    <Errand id="phone" say="폰에서 카톡 열어줘" about="같은 와이파이에 있는 Android 17 휴대폰도 함께 다뤄요. 거꾸로 폰에서 PC에 일을 시킬 수도 있어요." script={script}>
      <div className="handset">
        <div className="home">
          {['#FF6B6E', '#5DB6FF', '#2BC4B4', '#A398FF', '#FFB547', '#8C96A8', '#6FDDA0', '#5DB6FF', '#FF6B6E'].map((c, i) =>
            i === 4 ? <span key={i} ref={tile} style={{ background: c }}><svg viewBox="0 0 24 24"><path d="M12 5c-4.6 0-8 2.8-8 6.2 0 2.2 1.4 4 3.5 5.1L7 19.5l3.6-2.2c5 .5 9.4-2.2 9.4-6.1C20 7.8 16.6 5 12 5z" /></svg></span> : <span key={i} style={{ background: c }} />)}
        </div>
        <motion.div className="talks" initial={false} animate={{ scale: open ? 1 : 0, opacity: open ? 1 : 0 }} transition={soft}>
          <b>대화</b>
          {['민수', '가족', '회사'].map((n) => <p key={n}><i />{n}</p>)}
        </motion.div>
        <em>■ 멈춤</em>
      </div>
    </Errand>
  )
}

function Wait() {
  const [part, setPart] = useState(0)
  const [out, setOut] = useState(false)
  const script: Script = async (a) => {
    setOut(false)
    setPart(0)
    a.say('listening', '“다운로드 끝나면 압축 풀어줘”')
    await a.wait(600)
    a.say('working', '끝날 때까지 지켜보는 중')
    for (const p of [0.18, 0.31, 0.62, 0.7, 0.94, 1]) { setPart(p); await a.wait(420) }
    await a.wait(250)
    setOut(true)
    a.say('done', '압축을 풀었어요')
  }
  return (
    <Errand id="unzip" say="다운로드 끝나면 압축 풀어줘" about="창이나 알림을 대신 지켜보다가, 때가 되면 이어서 해요. “이거 끝나면 알려줘”도 됩니다." script={script}>
      {[-2, -1, 0, 1, 2].map((i) => (
        <motion.span key={i} className="unzipped" initial={false} animate={out ? { x: `${i * 78}%`, y: `${-62 + Math.abs(i) * 14}%`, rotate: i * 9, scale: 1 } : { x: '0%', y: '20%', rotate: 0, scale: 0.4 }} transition={{ type: 'spring', stiffness: 230, damping: 17, delay: out ? Math.abs(i) * 0.05 : 0 }}>
          <Icon name={i % 2 ? 'photo' : 'doc'} />
        </motion.span>
      ))}
      <div className="zip"><b>여행사진.zip</b><span><i style={{ width: `${part * 100}%` }} /></span><small>{part < 1 ? `${Math.round(part * 100)}%` : '다 받았어요'}</small></div>
    </Errand>
  )
}

function Every() {
  const [turn, setTurn] = useState(0)
  const [sorted, setSorted] = useState(false)
  const script: Script = async (a) => {
    setSorted(false)
    a.say('listening', '“매일 9시에 메일 정리해줘”')
    await a.wait(600)
    setTurn((t) => t + 1)
    await a.wait(1150)
    a.say('working', '9시예요. 메일을 정리하는 중')
    setSorted(true)
    await a.wait(900)
    a.say('done', '메일을 정리했어요')
  }
  const mails = Array.from({ length: 9 }, (_, i) => i)
  return (
    <Errand id="every" say="매일 9시에 메일 정리해줘" about="정한 시간이 되면 알아서 시작해요. 보내거나 지워야 할 때는 그때 다시 물어봅니다." script={script}>
      <svg className="clock-face" viewBox="0 0 100 100">
        <circle cx="50" cy="50" r="46" />
        {Array.from({ length: 12 }, (_, i) => <path key={i} d="M50 10v5" transform={`rotate(${i * 30} 50 50)`} />)}
        <motion.path className="hour" d="M50 50V28" initial={false} animate={{ rotate: turn * 360 - 90 }} transition={{ duration: 1.1, ease: [0.5, 0, 0.1, 1] }} style={{ originX: '50px', originY: '50px', transformBox: 'view-box' }} />
        <motion.path className="minute" d="M50 50V17" initial={false} animate={{ rotate: turn * 1440 }} transition={{ duration: 1.1, ease: [0.5, 0, 0.1, 1] }} style={{ originX: '50px', originY: '50px', transformBox: 'view-box' }} />
      </svg>
      <div className="post">
        {mails.map((i) => (
          <motion.span key={i} initial={false} animate={sorted ? { left: `${4 + (i % 3) * 32}%`, top: `${58 - Math.floor(i / 3) * 11}%`, rotate: 0 } : { left: `${(i * 37) % 71}%`, top: `${(i * 53) % 67}%`, rotate: ((i * 47) % 50) - 25 }} transition={{ ...soft, delay: i * 0.04 }}>
            <Icon name="mail" />
          </motion.span>
        ))}
      </div>
    </Errand>
  )
}

export function Errands() {
  return (
    <section className="errands">
      <h2>이런 일도 말로 시켜요</h2>
      <Files />
      <Phone />
      <Wait />
      <Every />
    </section>
  )
}
