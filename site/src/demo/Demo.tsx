import { Card } from '../triple/Card.tsx'
import { Dots, dotsAt } from '../triple/Dots.tsx'
import { Mark } from '../triple/Mark.tsx'
import { STATE } from '../triple/state.ts'
import { Wallpaper } from '../triple/Wallpaper.tsx'
import { Arrow, Icon, Win } from '../triple/Windows.tsx'
import { clamp, inOut, lerp, out3, seg, spring } from '../lib/ease.ts'
import { strokes } from '../lib/hangul.ts'
import { stateAt } from './cues.ts'

/** The demo film: one picture for every moment `t`, nothing remembered between two of them. */

type XY = readonly [number, number]
type Rect = readonly [x: number, y: number, w: number, h: number]

const DESK: Rect = [0, 0, 1920, 1080]
const NOTE: Rect = [420, 150, 900, 640]
const MAIL: Rect = [560, 110, 980, 760]
const BAR_NOTE: XY = [1095, 1040]
const BAR_MAIL: XY = [1023, 1040]
const SEND: XY = [1411, 800]

// where the camera looks: [from, seconds it takes, what it shows]
const LOOKS: [number, number, Rect, Rect?][] = [
  [0, 0, DESK, [340, 0, 1240, 1080]],
  [4.6, 1.1, [390, 76, 960, 660]],
  [7.9, 0.9, [400, 84, 1080, 720]],
  [12.5, 0.9, [390, 84, 940, 640]],
  [14.0, 0.9, DESK, [340, 0, 1240, 1080]],
  [17.5, 1.0, [540, 40, 1020, 740]],
  [19.3, 0.9, [380, 24, 1160, 880], [560, 20, 1000, 900]],
  [23.2, 1.1, DESK, [660, 0, 1260, 1080]],
  [26.3, 1.0, [1130, 560, 780, 470]],
]

function camera(t: number, W: number, H: number) {
  const pick = (l: (typeof LOOKS)[number]) => (H > W && l[3]) || l[2]
  let r: Rect = pick(LOOKS[0])
  for (const l of LOOKS) {
    if (t < l[0]) break
    const to = pick(l), p = l[1] ? inOut(seg(t, l[0], l[0] + l[1])) : 1
    r = [0, 1, 2, 3].map((i) => lerp(r[i], to[i], p)) as unknown as Rect
  }
  const s = Math.min(W / r[2], H / r[3])
  // never past the edge of the screen when it is wide enough to fill the frame
  const hold = (off: number, frame: number, world: number) => (world * s >= frame ? clamp(off, frame - world * s, 0) : (frame - world * s) / 2)
  return { s, x: hold(W / 2 - (r[0] + r[2] / 2) * s, W, 1920), y: hold(H / 2 - (r[1] + r[3] / 2) * s, H, 1080) }
}

// Triple's flights: [leaves, arrives, where, what it does there, until]
const FLIGHTS: [number, number, XY, string, number][] = [
  [3.6, 4.2, BAR_NOTE, '클릭', 4.8],
  [4.9, 5.4, [930, 330], '입력', 8.0],
  [8.0, 8.35, [980, 640], '', 12.7],
  [12.7, 13.05, [930, 630], '입력', 14.1],
  [16.8, 17.35, BAR_MAIL, '클릭', 17.9],
  [18.1, 18.5, [900, 246], '입력', 19.4],
  [19.45, 20.0, SEND, '클릭', 20.1],
  [22.95, 23.1, SEND, '클릭', 23.5],
]

// the user's pointer: [leaves, arrives, where]
const HAND: [number, number, XY][] = [
  [8.0, 8.75, [656, 470]],
  [10.0, 10.7, [1560, 900]],
  [21.3, 22.4, [1236, 504]],
  [23.2, 24.1, [1700, 700]],
]
const HAND_SEEN: [number, number][] = [[8.0, 10.9], [21.3, 24.2]]
const HAND_PRESS = [8.8, 22.75]

const TYPED: [number, number, string][] = [[5.6, 7.75, '장보기\n우유\n계란\n대파\n'], [7.8, 7.98, '두'], [12.9, 13.8, '부 두 모']]
const MINE: [number, number, string] = [9.0, 9.85, ' 30구']

const typedAt = (t: number, [from, to, text]: [number, number, string]) => {
  if (t < from) return ''
  const all = strokes(text)
  return all[Math.min(all.length - 1, Math.floor(seg(t, from, to) * all.length))]
}

const VOICE: { from: number; to: number; words: [number, string][] }[] = [
  { from: 0.25, to: 3.35, words: [[0.6, '트리플,'], [1.2, '메모장에'], [1.75, '장보기'], [2.15, '목록'], [2.5, '써줘']] },
  { from: 14.3, to: 16.7, words: [[14.6, '이거'], [14.95, '민수한테'], [15.45, '메일로'], [15.85, '보내줘']] },
  { from: 24.5, to: 26.5, words: [[24.8, '오늘'], [25.2, '뭐'], [25.5, '보냈어?']] },
]

/** Every sound, where it belongs (scripts/demo-sound.py). */
export const SOUNDS: [number, string][] = [
  ...VOICE.flatMap((v) => v.words.map(([at]) => [at, 'word'] as [number, string])),
  [2.95, 'yes'],
  ...FLIGHTS.filter((f) => f[3]).flatMap(([a, b]) => [[a, 'fly'], [b + 0.05, 'click']] as [number, string][]),
  ...[...TYPED, MINE].flatMap(([a, b, s]) => strokes(s).map((_, i, all) => [a + ((b - a) * i) / all.length, 'key'] as [number, string])),
  [8.0, 'pause'], [12.7, 'go'], [4.4, 'open'], [17.45, 'open'], [20.1, 'card'],
  ...HAND_PRESS.map((at) => [at, 'click'] as [number, string]),
  [23.3, 'whoosh'], [23.7, 'done'], [26.4, 'done'], [28.8, 'whoosh'], [29.35, 'lock'],
]

function flightNow(t: number) {
  let i = FLIGHTS.findLastIndex((f) => f[0] <= t)
  if (i < 0) return null
  const [leave, arrive, to, word, until] = FLIGHTS[i]
  if (t > until + 0.25) return null
  const before = FLIGHTS[i - 1]
  const from: XY = before && leave - before[4] < 0.6 ? before[2] : [to[0] - 420, to[1] - 380]
  const p = out3(seg(t, leave, arrive))
  const at = (q: number): XY => {
    const bow = Math.sin(q * Math.PI) * Math.hypot(to[0] - from[0], to[1] - from[1]) * 0.1
    return [lerp(from[0], to[0], q) + bow, lerp(from[1], to[1], q) - bow]
  }
  return { leave, arrive, to, word, until, p, at }
}

function Agent({ t }: { t: number }) {
  const f = flightNow(t)
  if (!f) return null
  const color = STATE[stateAt(t)[1]].color
  const since = t - f.arrive
  const close = f.word ? out3(seg(since, 0, 0.09)) : 0
  const rest = seg(since, 0.3, 0.45)
  const r = f.word ? lerp(lerp(30, 9, close), 16, rest) : 20
  const [x, y] = f.at(f.p)
  const gone = 1 - seg(t, f.until, f.until + 0.25)
  const ring = f.word ? seg(since, 0.06, 0.42) : 0
  const fromTouch = t - 8.0 // while the user has it: how long until it goes on
  const waiting = t > 10.7 && t < 12.7 ? (t - 10.7) / 2 : 0
  return (
    <g opacity={gone * seg(t, f.leave, f.leave + 0.08)}>
      {since < 0 &&
        [0.05, 0.1, 0.15, 0.2, 0.25].map((d, i) => {
          const [tx, ty] = f.at(out3(seg(t - d, f.leave, f.arrive)))
          return <circle key={d} cx={tx} cy={ty} r={7 - i * 1.2} fill={color} opacity={0.6 - i * 0.1} />
        })}
      {ring > 0 && ring < 1 && <circle cx={x} cy={y} r={14 + 56 * out3(ring)} fill="none" stroke={color} strokeWidth={6 - 5 * ring} />}
      <circle cx={x} cy={y} r={r + 14} fill="#141A24" opacity={0.9 * rest * (f.word ? 1 : 0) + (f.word ? 0 : seg(fromTouch, 0.2, 0.4))} />
      {dotsAt(f.p * 2.1, r).map(([dx, dy], i) => (
        <circle key={i} cx={x + dx} cy={y + dy} r={9} fill={color} />
      ))}
      {waiting > 0 && (
        <circle cx={x} cy={y} r={r + 24} fill="none" stroke="#141A24" strokeWidth={9} strokeLinecap="round" pathLength={1} strokeDasharray={`${waiting} 1`} transform={`rotate(-90 ${x} ${y})`} />
      )}
      {f.word && rest > 0 && (
        <g transform={`translate(${x + 36} ${y + 26}) scale(${0.7 + 0.3 * spring(since - 0.3)})`}>
          <rect width={86} height={46} rx={12} fill="#141A24" stroke={color} strokeWidth={2.5} />
          <text x={43} y={31} textAnchor="middle" fontSize={23} fontWeight={650} fill={color}>{f.word}</text>
        </g>
      )}
    </g>
  )
}

function Hand({ t }: { t: number }) {
  if (!HAND_SEEN.some(([a, b]) => t >= a && t <= b)) return null
  let at: XY = t < 15 ? [1660, 760] : [1560, 860]
  for (const [a, b, to] of HAND) {
    if (t < a) break
    const p = inOut(seg(t, a, b))
    at = [lerp(at[0], to[0], p) + Math.sin(p * Math.PI) * 26, lerp(at[1], to[1], p) + Math.sin(p * Math.PI) * 34]
  }
  const down = HAND_PRESS.some((p) => t > p - 0.04 && t < p + 0.12)
  return (
    <div className="hand" style={{ transform: `translate(${at[0]}px,${at[1]}px) scale(${down ? 0.86 : 1})` }}>
      <Arrow />
      <b>나</b>
    </div>
  )
}

function Bars({ t, on, color }: { t: number; on: number; color: string }) {
  return (
    <svg className="bars" viewBox="0 0 160 100" aria-hidden="true">
      {Array.from({ length: 11 }, (_, i) => {
        const h = 10 + on * (18 + 58 * Math.abs(Math.sin(t * (5.1 + (i % 4) * 1.3) + i * 1.7)) * (1 - Math.abs(i - 5) / 8))
        return <rect key={i} x={i * 14.6} y={50 - h / 2} width={8} height={h} rx={4} fill={color} />
      })}
    </svg>
  )
}

function Voice({ t }: { t: number }) {
  const v = VOICE.find((x) => t >= x.from && t < x.to + 0.4)
  if (!v) return null
  const inn = spring(t - v.from, 1.7, 0.75) * (1 - inOut(seg(t, v.to, v.to + 0.35)))
  const last = v.words[v.words.length - 1][0]
  const loud = v.words.some(([at]) => t > at - 0.05 && t < at + 0.4) ? 1 : 0.15
  return (
    <div className="voice" style={{ transform: `translateY(${(1 - inn) * 110}%)`, background: STATE.listening.color }}>
      <Bars t={t} on={loud} color="#141A24" />
      <p>
        {v.words.map(([at, word]) => (
          <span key={word} style={{ opacity: t >= at ? 1 : 0, transform: `translateY(${(1 - spring(t - at, 2.6, 0.6)) * 34}px)` }}>{word} </span>
        ))}
      </p>
      {v === VOICE[0] && t > last + 0.4 && <b style={{ transform: `scale(${spring(t - last - 0.4, 2.6, 0.55)}) rotate(-4deg)` }}>네.</b>}
    </div>
  )
}

function Pill({ t }: { t: number }) {
  const [from, state, text] = stateAt(t)
  if (!text) return null
  const { word, color } = STATE[state]
  const asked = VOICE.find((v) => t >= v.from && t < v.to)
  const heard = asked?.words.filter(([at]) => at <= t).map(([, w]) => w).join(' ')
  return (
    <div className="pill" style={{ borderColor: color, transform: `translateX(-50%) scale(${0.94 + 0.06 * spring(t - from, 2.4, 0.5)})` }}>
      <Dots size={34} color={color} angle={state === 'working' ? t * 2.4 : 0} />
      <b style={{ color }}>{word}</b>
      <span>{heard || text}</span>
      <small>Esc 두 번: 중지</small>
    </div>
  )
}

function Note({ t }: { t: number }) {
  const open = spring(t - 4.42, 1.8, 0.7)
  if (open <= 0) return null
  const text = TYPED.map((x) => typedAt(t, x)).join('')
  const lines = text.split('\n').map((l) => (l === '계란' ? l + typedAt(t, MINE) : l))
  const mine = t > 8.8 && t < 10.2
  const caret = mine ? lines.indexOf(lines.find((l) => l.startsWith('계란')) ?? '') : lines.length - 1
  return (
    <Win
      title="제목 없음 - 메모장"
      className="note"
      style={{ left: NOTE[0], top: NOTE[1], width: NOTE[2], height: NOTE[3], transform: `translateY(${(1 - open) * 420}px) scale(${lerp(0.35, 1, open)})`, transformOrigin: '67% 100%', opacity: seg(t, 4.42, 4.55) }}
    >
      <div className="menu"><span>파일</span><span>편집</span><span>보기</span></div>
      <div className="page">
        {lines.map((l, i) => (
          <p key={i} className={i === 0 ? 'head' : ''}>
            {l}
            {i === caret && t > 5.45 && (t * 1.9) % 1 < 0.62 && <i style={{ background: mine ? '#FFB547' : '#141A24' }} />}
          </p>
        ))}
      </div>
    </Win>
  )
}

function Letter({ t }: { t: number }) {
  const open = spring(t - 17.48, 1.8, 0.7)
  if (open <= 0 || t > 24.4) return null
  const off = inOut(seg(t, 23.25, 24.05))
  const pressed = t > 23.08 && t < 23.25
  return (
    <Win
      title="새 메일"
      className="letter"
      style={{
        left: MAIL[0], top: MAIL[1], width: MAIL[2], height: MAIL[3], transformOrigin: '50% 60%', opacity: seg(t, 17.48, 17.6) * (1 - seg(t, 23.9, 24.1)),
        transform: `translate(${off * 1150}px,${(1 - open) * 420 - off * 760}px) rotate(${off * 14}deg) scale(${lerp(0.35, 1, open) * lerp(1, 0.16, off)})`,
      }}
    >
      <div className="field"><span>받는 사람</span>{t > 18.6 && <b style={{ transform: `scale(${spring(t - 18.6, 2.6)})` }}>민수</b>}</div>
      <div className="field"><span>제목</span><p>{typedAt(t, [18.75, 19.05, '장보기'])}</p></div>
      <div className="body">
        {['우유', '계란 30구', '대파', '두부 두 모'].map((l, i) => t > 19.12 + i * 0.06 && <p key={l}>{l}</p>)}
      </div>
      <div className="foot"><span className={pressed ? 'send down' : 'send'}>보내기</span></div>
    </Win>
  )
}

function Ask({ t }: { t: number }) {
  if (t < 20.1 || t > 23.1) return null
  const inn = spring(t - 20.1, 1.9, 0.68) * (1 - inOut(seg(t, 22.86, 23.06)))
  return (
    <div className="ask" style={{ transform: `translate(-50%,${lerp(-560, 0, inn)}px)` }}>
      <Card
        title="“보내기” 버튼을 누를까요?"
        rows={[['받는 사람', '민수'], ['제목', '장보기'], ['내용', '“우유 계란 30구 대파 두부 두 모”']]}
        left={10 - (t - 20.1)}
        total={10}
        pressed={t > 22.72 ? 'yes' : undefined}
      />
    </div>
  )
}

function Answer({ t }: { t: number }) {
  if (t < 23.6) return null
  const inn = spring(t - 23.65, 1.9, 0.7)
  const asked = t > 26.4
  return (
    <div className="answer" style={{ transform: `translateX(${(1 - inn) * 760}px)` }}>
      <div className="answer-top"><Mark /> Triple</div>
      {!asked && <p>민수에게 메일을 보냈어요.</p>}
      {asked && (
        <>
          <em style={{ transform: `scale(${spring(t - 26.4, 2.4)})` }}>오늘 뭐 보냈어?</em>
          <p style={{ opacity: seg(t, 26.55, 26.7) }}>오늘 제가 보낸 건 1개예요. 버튼을 누른 기록이에요.</p>
          <p style={{ opacity: seg(t, 26.75, 26.9) }}><b>15:12</b> 민수에게 제목 장보기 (메일)</p>
        </>
      )}
    </div>
  )
}

function Taskbar({ t }: { t: number }) {
  const items = [['files', 0], ['browser', 0], ['mail', 17.35], ['note', 4.2]] as const
  return (
    <div className="taskbar">
      <div>
        <span className="tile"><Mark /></span>
        {items.map(([name, at]) => (
          <span key={name} className={at && t > at ? 'tile open' : 'tile'} style={{ transform: at && t > at ? `translateY(${-14 * Math.sin(Math.PI * seg(t, at, at + 0.35))}px)` : undefined }}>
            <Icon name={name} />
          </span>
        ))}
      </div>
      <time>오후 3:12</time>
    </div>
  )
}

function End({ t }: { t: number }) {
  if (t < 28.8) return null
  const p = inOut(seg(t, 28.8, 29.3))
  const lock = 1 - spring(t - 29.05, 1.25, 0.72)
  const up = spring(t - 29.55, 1.8, 0.7)
  const out = seg(t, 31.75, 32)
  return (
    <div className="end" style={{ clipPath: `inset(${(1 - p) * 100}% 0 0 0)`, opacity: 1 - out }}>
      <Mark spread={lock} />
      <h1 style={{ transform: `translateY(${(1 - up) * 160}px)`, opacity: seg(t, 29.55, 29.7) }}>말만 하세요.</h1>
    </div>
  )
}

export function Demo({ t, W, H }: { t: number; W: number; H: number }) {
  const c = camera(t, W, H)
  return (
    <div className={H > W ? 'film tall' : 'film'} style={{ width: W, height: H, background: STATE[stateAt(t)[1]].color }}>
      <div className="desk" style={{ transform: `translate(${c.x}px,${c.y}px) scale(${c.s})` }}>
        <Wallpaper />
        <Note t={t} />
        <Letter t={t} />
        <Taskbar t={t} />
        <Answer t={t} />
        <Ask t={t} />
        <svg className="over" viewBox="0 0 1920 1080"><Agent t={t} /></svg>
        <Hand t={t} />
      </div>
      <Pill t={t} />
      <Voice t={t} />
      <End t={t} />
    </div>
  )
}
