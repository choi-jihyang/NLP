import type { QuestionType } from './assignments'
import { get, put } from './client'

export type QuestionStat = {
  question_index: number
  type_label: string
  /** AI 도움을 받을 수 있는 원문제 정답률(%) */
  correct_rate: number
  /** AI 없이 푼 확인 문제 정답률(%). 확인 문제가 없는 문항이면 null */
  variant_rate: number | null
  avg_hint_steps: number
  /** 최종 제출한 학생 중 이 문항에서 AI에 한 번이라도 질문한 비율(%) */
  ai_used_rate: number
  /** 힌트 단계별 학생 수. [0단계, 1단계, …, 최대 단계] */
  hint_counts: number[]
}

export type MistakeRow = { label: string; rate: number; note: string | null; correct: boolean }
export type QuestionMistakes = { question_index: number; kind: 'CHOICE' | 'ANSWER' | 'TEST'; rows: MistakeRow[] }

export type DependencyRow = { student_id: number; student_name: string; question_index: number; hint_steps: number; variant_answer: string; cause: string }
export type SignalRow = { student_id: number; student_name: string; question_index: number; signals: string[] }

export type AssignmentReport = {
  assignment_id: number
  title: string
  submitted_count: number
  student_count: number
  assisted_correct_rate: number
  /** 과제에 확인 문제가 하나도 없으면 null */
  alone_variant_rate: number | null
  concept_check_ok_rate: number
  question_stats: QuestionStat[]
  mistakes: QuestionMistakes[]
  /** 오답률 30% 이상 문항마다 하나 */
  supplements: { question_index: number; rate: number; summary: string; items: string[] }[]
  dependency: DependencyRow[]
  signals: SignalRow[]
}

export type GradingItem = {
  answer_id: number
  student_name: string
  question_index: number
  points: number
  rubric: string[]
  content: string
  signals: string[]
  score: number | null
  feedback: string
}

export type RecordRow = { question_index: number; hint_steps: number; result: string; variant: string; concept_check: string; signal: string | null }
export type RecordTurn = { message: string; classification: string; attempt: boolean; leak_blocked: boolean }

export type StudentRecord = {
  student_id: number
  student_name: string
  assignment_title: string
  score: number
  max_score: number
  pending_points: number
  variant_passed: number
  variant_total: number
  variant_note: string
  hint_steps: number
  class_avg_hint_steps: number
  rows: RecordRow[]
  /** AI 도움을 쓰지 않았으면 null */
  conversation: { question_index: number; turns: RecordTurn[]; note: string } | null
}

export type ConceptStatus = 'CONFIRMED' | 'NEEDS_WORK' | 'UNCLEAR'

/** 결과 공개 뒤 문항별 내 결과와 정답 */
/** 결과 공개 뒤 내 리포트의 문항 한 개 (풀이 화면처럼 문제 · 내 답 · 정답) */
export type MyQuestionResult = {
  question_index: number
  type: QuestionType
  type_label: string
  prompt: string
  code: string
  choices: string[]
  /** 낸 답. 객관식은 선택지 번호("0"부터), 미제출이면 "" */
  my_answer: string
  /** 정오 · 테스트 통과 수 · 채점 대기 */
  result: string
  correct_answer: string
  correct_choice: number | null
  /** 받은 점수. 채점 전 · 미제출이면 null */
  earned: number | null
  points: number
  feedback: string
  hint_steps: number
}

export type MyReport = {
  assignment_title: string
  score: number
  max_score: number
  pending_points: number
  hint_steps: number
  concepts: { name: string; status: ConceptStatus; reason: string }[]
  misconceptions: string[]
  overconfident: string[]
  next_steps: string[]
  questions: MyQuestionResult[]
}

/** 교수자가 결과를 공개하기 전에는 내용 없이 released: false만 온다 */
export type MyReportResponse = { released: false; assignment_title: string } | ({ released: true } & MyReport)

const base = (assignmentId: number) => `/assignments/${assignmentId}`

export const getAssignmentReport = (assignmentId: number) => get<AssignmentReport>(`${base(assignmentId)}/report`)
export const getGradingList = (assignmentId: number) => get<GradingItem[]>(`${base(assignmentId)}/grading`)
export const gradeAnswer = (answerId: number, body: { score: number; feedback: string }) =>
  put<GradingItem>(`/answers/${answerId}/grade`, body)
export const getStudentRecord = (assignmentId: number, studentId: number) =>
  get<StudentRecord>(`${base(assignmentId)}/students/${studentId}/record`)
export const getMyReport = (assignmentId: number) => get<MyReportResponse>(`${base(assignmentId)}/my-report`)
