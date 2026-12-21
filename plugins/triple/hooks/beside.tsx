// The cell beside the prompt: four small marks, each a button. 🎤 says one request (a popup listens),
// ●/○ turns live listening on or off, ⚡ the fastest preset, ∴ opens the Triple pane. A press is posted
// to the hooks module.
import type { ClientModule } from 'claude-code'

type P = { live: boolean; fast?: boolean }
export const CELLS = ['voice', 'live', 'fast', 'pane'] as const
const W = 3 // columns per mark, so a column tells which mark was pressed

const Beside: ClientModule<P, number> = (props, surface) => {
  const { Box, Text } = surface.elements
  const hover = surface.state ?? -1
  surface.onPointer(ev => {
    const i = Math.floor(ev.x / W)
    const at = ev.type === 'leave' || i < 0 || i >= CELLS.length ? -1 : i
    if (at !== hover) surface.setState(at)
    if (ev.type === 'down' && ev.button === 'left' && at >= 0) surface.post({ press: CELLS[at] ?? 'voice' })
  })
  const marks = ['🎤', props.live ? '●' : '○', '⚡', '∴']
  const lit = [false, props.live, props.fast === true, false]
  const tint = [undefined, '#19C2B0', '#FFB020', undefined]
  return (
    <Box flexDirection="row">
      {marks.map((m, i) => (
        <Box key={`m-${i}`} width={W} justifyContent="center">
          <Text color={lit[i] ? tint[i] : undefined} bold={hover === i} dimColor={hover !== i && !lit[i]}>
            {m}
          </Text>
        </Box>
      ))}
    </Box>
  )
}
export default Beside
