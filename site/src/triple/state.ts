/** What Triple is doing, in the words and colours of its overlay (triple/overlay.py: PALETTE, _STATE_WORDS). */
export type State = 'listening' | 'working' | 'dry' | 'guide' | 'paused' | 'done' | 'stopped'

export const STATE: Record<State, { word: string; color: string }> = {
  listening: { word: '듣는 중', color: '#5DB6FF' },
  working: { word: '실행 중', color: '#2BC4B4' },
  dry: { word: '미리보기', color: '#A398FF' },
  guide: { word: '안내', color: '#5DB6FF' },
  paused: { word: '일시정지', color: '#FFB547' },
  done: { word: '완료', color: '#6FDDA0' },
  stopped: { word: '중지됨', color: '#8C96A8' },
}

export const INK = '#141A24'
export const PAPER = '#F4F6FA'
