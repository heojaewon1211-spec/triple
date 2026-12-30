import { useRef, useState } from 'react'
import { APK, CHANGES, GUIDE, MSI, MSI_SIZE, REPO, VERSION } from '../content/release.ts'
import { useStage } from '../engine/agent.ts'
import { Mark } from '../triple/Mark.tsx'

const PLUGIN = '/plugin install triple --marketplace heojaewon1211-spec/triple'

export function Links() {
  const link = useRef<HTMLAnchorElement>(null)
  const [copied, setCopied] = useState<'' | 'yes' | 'no'>('')
  const { ref } = useStage<HTMLElement>('links', 'working', async (a) => {
    a.say('guide', '여기가 트리플의 집이에요')
    await a.wait(500)
    await a.fly(link.current, '여기', [0.94, 0.75])
    await a.wait(4000)
    a.leave()
  })
  const copy = () =>
    navigator.clipboard.writeText(PLUGIN).then(() => setCopied('yes'), () => setCopied('no')).then(() => setTimeout(() => setCopied(''), 2500))

  return (
    <footer className="links" ref={ref}>
      <a className="repo" href={REPO} ref={link}><span>github.com/</span><span>heojaewon1211-spec</span><span>/triple</span></a>
      <div className="links-row">
        <div>
          <a className="go" href={MSI}>Windows용 {VERSION} 받기 <small>{MSI_SIZE}</small></a>
          <p>Windows 10(2004 이후) 또는 11, 마이크, Claude Pro 또는 Max 요금제가 필요해요.</p>
        </div>
        <ul>
          <li><a href={GUIDE}>처음 시작하기</a></li>
          <li><a href={APK}>안드로이드 앱 받기</a></li>
          <li><a href={CHANGES}>2.8.1에서 달라진 점</a></li>
        </ul>
        <div>
          <p>Claude 앱 안에서 쓰려면 Code 탭에 이 줄을 붙여 넣으세요.</p>
          <p className="command"><code>{PLUGIN}</code><button onClick={copy}>{copied === 'yes' ? '복사했어요' : copied === 'no' ? '직접 선택해 주세요' : '복사'}</button></p>
        </div>
      </div>
      <p className="last"><Mark /> 트리플은 MIT 라이선스로 공개한 독립 프로젝트예요. Anthropic, Microsoft, Google의 공식 제품이 아닙니다.</p>
    </footer>
  )
}
