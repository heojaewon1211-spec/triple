// Renders the demo film (src/demo) to public/. Needs playwright, ffmpeg, and python3 with numpy.
//   npm run dev -- --port 5173      in one terminal
//   node scripts/render-demo.mjs    in another
import { createRequire } from 'node:module'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { cpus, tmpdir } from 'node:os'

const { chromium } = createRequire(import.meta.url)('playwright')
const FPS = 60, POSTER = 22.6
const FORMATS = [['wide', 1920, 1080, 25], ['tall', 1080, 1350, 26]]
const only = process.argv[2]
const ff = (...a) => execFileSync('ffmpeg', ['-y', '-loglevel', 'error', ...a], { stdio: 'inherit' })

const browser = await chromium.launch()
for (const [name, W, H, crf] of FORMATS.filter(([n]) => !only || n === only)) {
  const dir = mkdtempSync(`${tmpdir()}/film-`)
  const open = async () => {
    const page = await browser.newPage({ viewport: { width: W, height: H } })
    await page.goto(`http://localhost:5173/film.html?still&w=${W}&h=${H}`)
    for (let t = 0; t < 32; t += 0.5) await page.evaluate((x) => window.seek(x), t) // every letter asks for its font once
    await page.evaluate(() => document.fonts.ready)
    await page.waitForTimeout(500)
    return page
  }
  const pages = await Promise.all(Array.from({ length: Math.min(6, cpus().length) }, open))
  const film = await pages[0].evaluate(() => window.film)
  const frames = Math.round(film.DURATION * FPS)
  let next = 0
  await Promise.all(pages.map(async (page) => {
    while (next < frames) {
      const i = next++
      await page.evaluate((t) => window.seek(t), i / FPS)
      await page.screenshot({ path: `${dir}/${String(i).padStart(5, '0')}.jpg`, type: 'jpeg', quality: 95 })
    }
  }))
  writeFileSync(`${dir}/sounds.json`, JSON.stringify(film))
  execFileSync('python3', [new URL('demo-sound.py', import.meta.url).pathname, `${dir}/sounds.json`, `${dir}/sound.wav`], { stdio: 'inherit' })
  ff('-framerate', String(FPS), '-i', `${dir}/%05d.jpg`, '-i', `${dir}/sound.wav`, '-c:v', 'libx264', '-preset', 'slow', '-crf', String(crf),
    '-pix_fmt', 'yuv420p', '-g', '60', '-c:a', 'aac', '-b:a', '128k', '-shortest', '-movflags', '+faststart', `public/demo-${name}.mp4`)
  ff('-i', `${dir}/${String(Math.round(POSTER * FPS)).padStart(5, '0')}.jpg`, '-q:v', '4', `public/demo-${name}.jpg`)
  rmSync(dir, { recursive: true })
  for (const p of pages) await p.close()
  console.log(name, 'done')
}
await browser.close()
