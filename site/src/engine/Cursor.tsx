import { useEffect, useRef } from 'react'
import { INK, STATE } from '../triple/state.ts'
import { dotsAt } from '../triple/Dots.tsx'
import { clamp, lerp, out3, seg, spring } from '../lib/ease.ts'
import { flight, useAgent } from './agent.ts'

/** Triple's three dots, as its overlay moves them: they turn while they fly, close into a point and send out one ring. */
export function Cursor() {
  const { state } = useAgent()
  const color = useRef('')
  const svg = useRef<SVGSVGElement>(null)
  useEffect(() => { color.current = STATE[state].color }, [state])

  useEffect(() => {
    const g = svg.current!
    const all = <T extends SVGElement>(q: string) => [...g.querySelectorAll<T>(q)]
    const trail = all('.trail'), dots = all('.dot'), [ringOut, ringIn] = all('.ring'), [disc] = all('.disc'), [clock] = all('.clock')
    const chip = g.querySelector<SVGGElement>('.chip')!, chipBox = chip.querySelector('rect')!, chipText = chip.querySelector('text')!
    const set = (e: Element, a: Record<string, string | number>) => { for (const k in a) e.setAttribute(k, String(a[k])) }
    let x = innerWidth / 2, y = 30, fromX = x, fromY = y, seen = 0, began = 0, word = ''
    const past: [number, number][] = []
    let id = 0

    const draw = (now: number) => {
      id = requestAnimationFrame(draw)
      seen = clamp(seen + (flight.to ? 0.12 : -0.08))
      if (!seen) {
        if (g.style.opacity !== '0') g.style.opacity = '0'
        ;[x, y] = [innerWidth / 2, 34] // next time it comes out of the bar at the top
        past.length = 0
        return
      }
      g.style.opacity = String(seen)
      if (flight.to) {
        if (flight.began !== began) [began, fromX, fromY] = [flight.began, x, y]
        const r = flight.to.getBoundingClientRect()
        const gx = r.left + r.width * flight.at[0], gy = r.top + r.height * flight.at[1]
        const q = out3(seg(now, began, began + flight.lasts))
        const bow = Math.sin(q * Math.PI) * Math.min(90, Math.hypot(gx - fromX, gy - fromY) * 0.12)
        x = lerp(fromX, gx, q) + bow
        y = lerp(fromY, gy, q) - bow
      }
      past.unshift([x, y])
      past.length = Math.min(past.length, 16)
      const since = (now - began - flight.lasts) / 1000
      const c = color.current, w = flight.word
      const close = w ? out3(seg(since, 0, 0.09)) : 0, rest = seg(since, 0.3, 0.45), ring = w ? seg(since, 0.06, 0.45) : 0
      const r = w ? lerp(lerp(19, 6, close), 10, rest) : 11
      const dark = w ? rest : seg(since, -0.2, 0)
      dotsAt(out3(seg(now, began, began + flight.lasts)) * 2.1, r).forEach(([dx, dy], i) =>
        set(dots[i], { cx: x + dx, cy: y + dy, r: 5.6, fill: flight.hollow ? INK : c, stroke: flight.hollow ? c : INK, 'stroke-width': flight.hollow ? 2.6 : 2.4 * (1 - dark) }))
      trail.forEach((e, i) => {
        const p = past[(i + 1) * 3 - 1]
        set(e, p && since < 0 ? { cx: p[0], cy: p[1], r: 5 - i, opacity: 0.5 - i * 0.1 } : { opacity: 0 })
      })
      set(disc, { cx: x, cy: y, r: 21, opacity: dark })
      const rr = 8 + 38 * out3(ring), on = ring > 0 && ring < 1 ? 1 : 0
      set(ringOut, { cx: x, cy: y, r: rr, 'stroke-width': 8 * (1 - ring), opacity: on })
      set(ringIn, { cx: x, cy: y, r: rr, 'stroke-width': 4 * (1 - ring), stroke: c, opacity: on })
      set(clock, { cx: x, cy: y, opacity: flight.wait ? 1 : 0, 'stroke-dasharray': `${flight.wait} 1`, transform: `rotate(-90 ${x} ${y})` })
      const wide = 22 + w.length * 14
      if (w !== word) {
        word = w
        chipText.textContent = w
        set(chipBox, { width: wide })
      }
      const beside = x + 26 + wide > innerWidth ? x - 20 - wide : x + 20 // never off the edge of the screen
      set(chip, { opacity: w ? rest : 0, transform: `translate(${beside} ${y + 15}) scale(${0.7 + 0.3 * spring(since - 0.3)})` })
      set(chipBox, { stroke: c })
      set(chipText, { fill: c })
    }
    id = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(id)
  }, [])

  return (
    <svg ref={svg} className="cursor" aria-hidden="true" style={{ opacity: 0 }}>
      {[0, 1, 2, 3, 4].map((i) => <circle key={i} className="trail" fill={INK} />)}
      <circle className="ring" fill="none" stroke={INK} />
      <circle className="ring" fill="none" />
      <circle className="disc" fill={INK} />
      {[0, 1, 2].map((i) => <circle key={i} className="dot" />)}
      <circle className="clock" r="29" fill="none" stroke={INK} strokeWidth="6" strokeLinecap="round" pathLength="1" />
      <g className="chip">
        <rect height="28" rx="8" fill={INK} strokeWidth="1.5" />
        <text x="11" y="19" fontSize="14" fontWeight="650" />
      </g>
    </svg>
  )
}
