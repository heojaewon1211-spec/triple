/** Text the way a Korean keyboard puts it down: ㅈ, 자, 장. One entry for every key pressed. */
const LEAD = [...'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ']

export function strokes(text: string): string[] {
  const out: string[] = []
  let done = ''
  for (const ch of text) {
    const code = ch.charCodeAt(0) - 0xac00
    if (code >= 0 && code < 11172) {
      const tail = code % 28
      out.push(done + LEAD[Math.floor(code / 588)])
      if (tail) out.push(done + String.fromCharCode(0xac00 + code - tail))
    }
    done += ch
    out.push(done)
  }
  return out
}
