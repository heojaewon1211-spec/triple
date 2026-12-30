/** Triple's on-screen mark: three dots in a triangle, `r` from the middle (Overlay._dots). */
export function dotsAt(angle: number, r: number) {
  return [0, 1, 2].map((i) => {
    const a = angle - Math.PI / 2 + (i * 2 * Math.PI) / 3
    return [Math.cos(a) * r, Math.sin(a) * r] as const
  })
}

type Props = { size?: number; color?: string; hollow?: boolean; angle?: number; r?: number; dot?: number; className?: string }

export function Dots({ size = 24, color = 'currentColor', hollow, angle = 0, r = 7, dot = 3.6, className }: Props) {
  return (
    <svg className={className} width={size} height={size} viewBox="-12 -12 24 24" aria-hidden="true">
      {dotsAt(angle, r).map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={hollow ? dot - 0.8 : dot} fill={hollow ? 'none' : color} stroke={color} strokeWidth={hollow ? 1.8 : 0} />
      ))}
    </svg>
  )
}
