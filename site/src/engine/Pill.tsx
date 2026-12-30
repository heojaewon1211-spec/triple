import { Dots } from '../triple/Dots.tsx'
import { STATE } from '../triple/state.ts'
import { goOn, stopAll, useAgent } from './agent.ts'

/** The bar Triple keeps at the top of the screen. Here it is the page's: it says what goes on and stops it. */
export function Pill() {
  const { state, text, stopped, stage } = useAgent()
  const { word, color } = STATE[state]
  const away = stage === 'hero' && !stopped
  return (
    <button
      className={'pill' + (away ? ' away' : '')}
      style={{ borderColor: color }}
      tabIndex={away ? -1 : 0}
      aria-label={stopped ? '움직임 이어서 보기' : '움직임 모두 멈추기'}
      onClick={stopped ? goOn : stopAll}
    >
      <Dots size={20} color={color} hollow={state === 'dry'} className={state === 'working' ? 'turning' : ''} />
      <b style={{ color }}>{word}</b>
      {text && <span className="pill-text">{text}</span>}
      <small>{stopped ? '눌러서 이어 보기' : <><i className="keys">Esc 두 번: 중지</i><i className="taps">중지</i></>}</small>
    </button>
  )
}
