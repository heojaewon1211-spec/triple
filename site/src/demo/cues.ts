import type { State } from '../triple/state.ts'

/** The film's timetable. The page reads it too: its colour follows what Triple does in the film. */
export const DURATION = 32

export const STATES: [from: number, state: State, text: string][] = [
  [0, 'listening', '말씀하세요'],
  [3.5, 'working', '메모장에 입력'],
  [8.0, 'paused', '직접 조작 중 - 손을 떼면 2초 뒤 이어서 해요'],
  [12.7, 'working', '메모장에 이어서 입력'],
  [14.2, 'listening', '말씀하세요'],
  [16.7, 'working', '민수에게 메일 쓰기'],
  [20.1, 'paused', '확인을 기다리는 중'],
  [23.1, 'done', '메일을 보냈어요'],
  [24.5, 'listening', '말씀하세요'],
  [26.4, 'done', '이 PC의 기록에서 바로 대답'],
  [28.8, 'working', ''],
]

export const CHAPTERS: { at: number; name: string; about: string }[] = [
  { at: 0, name: '듣고', about: '“트리플”이라고 부르면 들어요' },
  { at: 3.5, name: '하고', about: '메모장을 열고 적어요' },
  { at: 8.0, name: '비켜주고', about: '내가 만지면 바로 멈춰요' },
  { at: 14.2, name: '물어보고', about: '보내기 전에 받는 사람을 보여줘요' },
  { at: 24.5, name: '기억해요', about: '무엇을 보냈는지 대답해요' },
]

export const stateAt = (t: number) => STATES.findLast(([from]) => from <= t) ?? STATES[0]
export const chapterAt = (t: number) => CHAPTERS.findLastIndex((c) => c.at <= t)
