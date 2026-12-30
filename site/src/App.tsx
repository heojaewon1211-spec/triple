import { useEffect } from 'react'
import { MotionConfig } from 'motion/react'
import { start } from './engine/agent.ts'
import { Cursor } from './engine/Cursor.tsx'
import { Pill } from './engine/Pill.tsx'
import { Errands } from './sections/Errands.tsx'
import { Hero } from './sections/Hero.tsx'
import { Instant } from './sections/Instant.tsx'
import { Learn } from './sections/Learn.tsx'
import { Links } from './sections/Links.tsx'
import { Maker } from './sections/Maker.tsx'
import { Modes } from './sections/Modes.tsx'
import { Ask, Yield } from './sections/Yours.tsx'

export default function App() {
  useEffect(start, [])
  return (
    <MotionConfig reducedMotion="user">
      <Pill />
      <Hero />
      <main>
        <Instant />
        <Modes />
        <Yield />
        <Ask />
        <Learn />
        <Errands />
        <Maker />
      </main>
      <Links />
      <Cursor />
    </MotionConfig>
  )
}
