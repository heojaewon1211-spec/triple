import type { CSSProperties, ReactNode } from 'react'

/** A plain window: enough of one to know what it is, nobody's brand. Sizes follow its font-size. */
export function Win({ title, className = '', style, children }: { title: string; className?: string; style?: CSSProperties; children: ReactNode }) {
  return (
    <div className={`win ${className}`} style={style}>
      <div className="win-bar">
        <span>{title}</span>
        <svg viewBox="0 0 60 12" aria-hidden="true"><path d="M2 6h9M25 1.5h9v9h-9zM49 1.5l9 9M58 1.5l-9 9" /></svg>
      </div>
      {children}
    </div>
  )
}

/** The user's own pointer. */
export function Arrow({ className, style }: { className?: string; style?: CSSProperties }) {
  return (
    <svg className={className} style={style} viewBox="0 0 24 30" aria-hidden="true">
      <path d="M3 2v21l5.4-5 3.7 8.4 4-1.7-3.7-8.3H20z" fill="#fff" stroke="#141a24" strokeWidth="1.8" strokeLinejoin="round" />
    </svg>
  )
}

const ICONS = {
  files: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" fill="#FFB547" />,
  browser: <g><circle cx="12" cy="12" r="9" fill="#5DB6FF" /><path d="M3 12h18M12 3c-6 6-6 12 0 18M12 3c6 6 6 12 0 18" fill="none" stroke="#fff" strokeWidth="1.5" /></g>,
  mail: <g><rect x="3" y="5" width="18" height="14" rx="2.5" fill="#FF6B6E" /><path d="M4 7.5l8 6 8-6" fill="none" stroke="#fff" strokeWidth="1.8" /></g>,
  note: <g><rect x="5" y="3" width="14" height="18" rx="2" fill="#fff" stroke="#8C96A8" strokeWidth="1" /><path d="M8 8h8M8 12h8M8 16h5" stroke="#5DB6FF" strokeWidth="1.8" /></g>,
  bin: <path d="M6 8h12l-1.2 12.2a1 1 0 0 1-1 .8H8.2a1 1 0 0 1-1-.8zM5 5h14v2H5zM10 3h4v2h-4z" fill="#8C96A8" />,
  photo: <g><rect x="3" y="5" width="18" height="14" rx="2.5" fill="#A398FF" /><path d="M5 17l5-6 4 4 2-2 3 4z" fill="#141A24" /></g>,
  doc: <g><path d="M6 3h8l4 4v14H6z" fill="#fff" stroke="#5DB6FF" strokeWidth="1.4" /><path d="M9 11h6M9 14.5h6M9 18h4" stroke="#5DB6FF" strokeWidth="1.4" /></g>,
}
export type IconName = keyof typeof ICONS

export function Icon({ name, className, style }: { name: IconName; className?: string; style?: CSSProperties }) {
  return <svg className={className} style={style} viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>
}
