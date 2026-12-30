/** The logo: a mouse pointer made of three pieces (triple/appui/index.html, #mark). */
export function Mark({ className, spread = 0 }: { className?: string; spread?: number }) {
  const s = spread
  return (
    <svg className={className} viewBox="12 10 76 86" aria-hidden="true">
      <g fill="currentColor" stroke="currentColor" strokeWidth="5" strokeLinejoin="round">
        <path d="M23 20 L23 74 L41 57 Z" transform={`translate(${-60 * s} ${30 * s}) rotate(${-50 * s} 30 50)`} />
        <path d="M33 17 L78 50 L50 51 Z" transform={`translate(${50 * s} ${-60 * s}) rotate(${60 * s} 55 40)`} />
        <path
          d="M52 64 L62 82"
          strokeWidth="16"
          strokeLinecap="round"
          fill="none"
          transform={`translate(${30 * s} ${80 * s}) rotate(${-90 * s} 57 73)`}
        />
      </g>
    </svg>
  )
}
