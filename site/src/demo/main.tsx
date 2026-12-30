import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import '@fontsource/do-hyeon'
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css'
import '../triple/triple.css'
import './demo.css'
import { DURATION } from './cues.ts'
import { Demo, SOUNDS } from './Demo.tsx'

// film.html?w=1920&h=1080 : seek(t) draws one moment, for scripts/render-demo.mjs. Without ?still it plays.
const q = new URLSearchParams(location.search)
const W = Number(q.get('w') ?? 1920), H = Number(q.get('h') ?? 1080)
const root = createRoot(document.getElementById('root')!)
const seek = (t: number) => flushSync(() => root.render(<Demo t={t} W={W} H={H} />))
Object.assign(window, { seek, film: { DURATION, SOUNDS } })
seek(0)
if (!q.has('still')) {
  const began = performance.now()
  const tick = () => { seek(((performance.now() - began) / 1000) % DURATION); requestAnimationFrame(tick) }
  tick()
}
