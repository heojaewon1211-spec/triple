// node scripts/stills.mjs OUT.png WIDTH HEIGHT t1 t2 ... : moments of the film on one sheet, to look at while working on it
import { createRequire } from 'node:module'
import { execFileSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
const { chromium } = createRequire(import.meta.url)('playwright')
const [out, w, h, ...ts] = process.argv.slice(2)
const dir = mkdtempSync(tmpdir() + '/stills-')
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: +w, height: +h } })
p.on('pageerror', (e) => console.log('ERR', e.message))
await p.goto(`http://localhost:5173/film.html?still&w=${w}&h=${h}`)
await p.evaluate(() => document.fonts.ready)
for (const t of ts) await p.evaluate((x) => window.seek(x), +t)
await p.waitForTimeout(700)
for (const [i, t] of ts.entries()) {
  await p.evaluate((x) => window.seek(x), +t)
  await p.screenshot({ path: `${dir}/${String(i).padStart(3, '0')}.png` })
}
await b.close()
const cols = +w > +h ? 3 : 6
execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', `${dir}/%03d.png`, '-vf', `scale=${+w > +h ? 640 : 320}:-1,tile=${cols}x${Math.ceil(ts.length / cols)}:padding=6:color=white`, '-frames:v', '1', out])
