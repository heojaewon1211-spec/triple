import { useEffect, useRef, useState } from 'react'
import { CHAPTERS, chapterAt, stateAt } from '../demo/cues.ts'
import { MSI, MSI_SIZE, REPO, VERSION } from '../content/release.ts'
import { calm, ground, useAgent, useStage } from '../engine/agent.ts'
import { Mark } from '../triple/Mark.tsx'

const tall = matchMedia('(max-width: 760px)').matches
const base = import.meta.env.BASE_URL

export function Hero() {
  const video = useRef<HTMLVideoElement>(null)
  const list = useRef<HTMLOListElement>(null)
  const click = useRef<HTMLSpanElement>(null)
  const [chapter, setChapter] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [loud, setLoud] = useState(false)
  const { stage, stopped } = useAgent()

  // the headline says that Triple does the clicking, so it does
  const { ref, play } = useStage<HTMLElement>('hero', 'listening', async (a) => {
    await a.wait(1500)
    a.say('working', '')
    await a.press(click.current, [0.5, 0.96])
    await a.wait(1100)
    a.leave()
  })

  useEffect(() => {
    const v = video.current!
    if (stopped) v.pause()
    else if (!calm()) v.play().catch(() => {}) // not allowed to start by itself: the button does it
  }, [stopped])

  // the page takes on the colour of what Triple does in the film
  useEffect(() => {
    if (stage !== 'hero') return
    let id = 0
    const follow = () => {
      id = requestAnimationFrame(follow)
      const t = video.current!.currentTime
      const i = chapterAt(t)
      ground(stateAt(t)[1])
      setChapter(i)
      const from = CHAPTERS[i].at, to = CHAPTERS[i + 1]?.at ?? 32
      list.current!.children[i]?.setAttribute('style', `--p:${(t - from) / (to - from)}`)
    }
    follow()
    return () => cancelAnimationFrame(id)
  }, [stage])

  const toggle = () => { const v = video.current!; if (v.paused) v.play().catch(() => {}); else v.pause() }

  return (
    <header className="hero" ref={ref} id="top">
      <div className="hero-film">
        <video
          ref={video}
          src={`${base}demo-${tall ? 'tall' : 'wide'}.mp4`}
          poster={`${base}demo-${tall ? 'tall' : 'wide'}.jpg`}
          width={tall ? 1080 : 1920}
          height={tall ? 1350 : 1080}
          muted={!loud}
          loop
          playsInline
          preload="auto"
          onClick={toggle}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          aria-label="시연 영상: 말로 시키면 트리플이 메모장에 장보기 목록을 쓰고, 사용자가 만지면 비켜주고, 메일을 보내기 전에 물어봅니다."
        />
      </div>

      <div className="hero-side">
        <nav aria-label="바로 가기">
          <a className="brand" href="#top"><Mark /> 트리플</a>
          <a href={REPO}>GitHub</a>
        </nav>
        <ol className="chapters" ref={list} aria-label="영상 장면">
          {CHAPTERS.map((c, i) => (
            <li key={c.name} className={i === chapter ? 'on' : ''}>
              <button onClick={() => { video.current!.currentTime = c.at + 0.02; if (!stopped) video.current!.play().catch(() => {}) }}>
                <b>{c.name}</b>
                <span>{c.about}</span>
              </button>
            </li>
          ))}
        </ol>
        <div className="hero-buttons">
          <button onClick={toggle} aria-label={playing ? '영상 멈추기' : '영상 재생'}>
            <svg viewBox="0 0 24 24" aria-hidden="true">{playing ? <path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" /> : <path d="M7 4.5v15l12-7.5z" />}</svg>
          </button>
          <button onClick={() => { setLoud(!loud); if (!loud) video.current!.play().catch(() => {}) }}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h4l5 4V5L8 9z" />{loud ? <path className="line" d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11" /> : <path className="line" d="M16.5 9.5l5 5M21.5 9.5l-5 5" />}</svg>
            {loud ? '소리 끄기' : '소리 켜기'}
          </button>
        </div>
        <p className="made">2.8.1의 화면을 그대로 본떠 다시 그린 영상이에요.</p>
      </div>

      <h1>
        <span>말만 하세요.</span>{' '}
        <span><span ref={click} className="press-me" onClick={() => play(async (a) => { await a.press(click.current, [0.5, 0.96]); await a.wait(900); a.leave() })}>클릭은</span> 트리플이 합니다.</span>
      </h1>
      <div className="hero-foot">
        <p>Claude가 내 Windows 화면을 보고, 누르고, 글을 씁니다. 나는 지켜보다가 언제든 끼어들면 돼요.</p>
        <div>
          <a className="go" href={MSI}>Windows용 {VERSION} 받기 <small>{MSI_SIZE}</small></a>
          <p>Windows 10·11과 Claude Pro 또는 Max 요금제가 필요해요. API 키는 필요 없어요.</p>
        </div>
      </div>
    </header>
  )
}
