import { useState } from 'react'
import { ME } from '../content/me.ts'
import { DAYS } from '../content/release.ts'
import { calm, useAgent, useStage } from '../engine/agent.ts'
import { strokes } from '../lib/hangul.ts'
import { Win } from '../triple/Windows.tsx'

const TEXT = ME.lines.join('\n')
const MOST = Math.max(...DAYS.map((d) => d.commits))

export function Maker() {
  const [typed, setTyped] = useState(calm() ? TEXT : '')
  const [grown, setGrown] = useState(calm())
  const { stopped } = useAgent()
  const { ref } = useStage<HTMLElement>('maker', 'listening', async (a) => {
    a.say('working', '소개를 적는 중')
    setGrown(true)
    if (typed === TEXT) return a.say('done', '소개를 적었어요')
    await a.wait(300)
    for (const s of strokes(TEXT)) { setTyped(s); await a.wait(s.endsWith('\n') ? 160 : 26) }
    a.say('done', '소개를 적었어요')
  })
  const links = [...(ME.email ? [{ name: ME.email, url: `mailto:${ME.email}` }] : []), ...ME.links]

  return (
    <section className="maker" ref={ref}>
      <div className="maker-me">
        <h2>만든 사람</h2>
        <Win title="소개.txt - 메모장">
          <p className="maker-name">{ME.name}{ME.job && <small>{ME.job}</small>}</p>
          {/* all of it is there for a screen reader, and keeps the window's size while Triple types */}
          <p className="maker-text"><span>{TEXT}</span><span aria-hidden="true">{stopped ? TEXT : typed}<i /></span></p>
        </Win>
        <p className="maker-links">
          <a href={`https://github.com/${ME.name}`}>GitHub 프로필</a>
          {links.map((l) => <a key={l.url} href={l.url}>{l.name}</a>)}
        </p>
      </div>
      <div className="days">
        <h3>트리플이 자란 여드레</h3>
        <ol className={grown || stopped ? 'grown' : ''}>
          {DAYS.map((d, i) => (
            <li key={d.date} style={{ '--w': d.commits / MOST, '--i': i } as React.CSSProperties}>
              <time>{d.date}</time>
              <div><i /><span>커밋 {d.commits}개</span></div>
              <p><b>{d.version}</b> {d.what}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
