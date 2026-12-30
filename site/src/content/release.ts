export const REPO = 'https://github.com/heojaewon1211-spec/triple'
export const VERSION = '2.8.1'
const files = `${REPO}/releases/download/v${VERSION}`
export const MSI = `${files}/Triple-${VERSION}-x64.msi`
export const MSI_SIZE = '161MB'
export const APK = `${files}/Triple-Phone-${VERSION}.apk`
export const GUIDE = `${REPO}/blob/main/docs/시작하기.md`
export const CHANGES = `${REPO}/blob/main/CHANGELOG.md`

/** Commits a day and what came out of it, counted in Korean time from `git log` and the releases up to 2.8.1. */
export const DAYS: { date: string; commits: number; version: string; what: string }[] = [
  { date: '12월 21일', commits: 59, version: '0.1.0', what: '첫 버전. 화면을 보고, 누르고, 말을 들어요' },
  { date: '12월 22일', commits: 41, version: '0.3.0', what: '한 번 보여준 일을 배워요' },
  { date: '12월 23일', commits: 30, version: '1.4.0', what: '쉬운 말은 Claude 없이 바로 해요' },
  { date: '12월 24일', commits: 24, version: '1.5.0', what: '트리플만의 창이 생겨요' },
  { date: '12월 25일', commits: 60, version: '1.7.0', what: '도우미 둘이 파일 일을 나눠 해요' },
  { date: '12월 26일', commits: 73, version: '2.7.0', what: '안드로이드 폰까지 이어져요' },
  { date: '12월 27일', commits: 56, version: '2.8.0', what: '먼저 말을 거는 비서가 돼요' },
  { date: '12월 28일', commits: 1, version: '2.8.1', what: '보내기 전에 누구에게 무엇이 가는지 보여줘요' },
]
