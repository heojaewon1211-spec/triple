export const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v))
export const seg = (t: number, from: number, to: number) => clamp((t - from) / (to - from))
export const lerp = (a: number, b: number, p: number) => a + (b - a) * p
export const out3 = (p: number) => 1 - (1 - p) ** 3
export const inOut = (p: number) => (p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2)
/** A spring let go at 0 that settles at 1 with one small overshoot. `p` is seconds since then. */
export const spring = (p: number, freq = 2.1, damp = 0.62) => {
  if (p <= 0) return 0
  const w = freq * 2 * Math.PI
  const wd = w * Math.sqrt(1 - damp * damp)
  return 1 - Math.exp(-damp * w * p) * (Math.cos(wd * p) + ((damp * w) / wd) * Math.sin(wd * p))
}
