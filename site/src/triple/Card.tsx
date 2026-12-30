/** The card before something final (2.8.1): who gets it and what it says, in two columns. */
type Props = {
  title: string
  rows: [label: string, words: string][]
  left: number
  total: number
  pressed?: 'yes' | 'no'
  onAnswer?: (yes: boolean) => void
}

export function Card({ title, rows, left, total, pressed, onAnswer }: Props) {
  const Tag = onAnswer ? 'button' : 'span'
  return (
    <div className="card">
      <b className="card-ask">확인이 필요해요</b>
      <p className="card-title">{title}</p>
      <dl>
        {rows.map(([label, words]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{words}</dd>
          </div>
        ))}
      </dl>
      <i className="card-bar"><i style={{ transform: `scaleX(${Math.max(0, left / total)})` }} /></i>
      <div className="card-row">
        <small>{Math.max(0, left).toFixed(1)}초 뒤 취소</small>
        <Tag className={'card-no' + (pressed === 'no' ? ' down' : '')} onClick={onAnswer && (() => onAnswer(false))}>취소</Tag>
        <Tag className={'card-yes' + (pressed === 'yes' ? ' down' : '')} onClick={onAnswer && (() => onAnswer(true))}>지금 실행</Tag>
      </div>
    </div>
  )
}
