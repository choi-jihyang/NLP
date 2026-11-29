import { useEffect, useRef } from 'react'

import type { AnswerState, StudentQuestion } from '../../../api/submissions'

/** index 다음부터(끝에 닿으면 처음부터) 아직 안 낸 문항. 없으면 null */
export const nextUnsubmitted = (
  questions: StudentQuestion[],
  answers: Record<number, AnswerState>,
  index: number,
): number | null => {
  for (let step = 1; step < questions.length; step++) {
    const i = (index + step) % questions.length
    if (answers[questions[i].seq]?.status !== 'SUBMITTED') return i
  }
  return null
}

/**
 * 지금 문항을 처음 제출해 '제출됨'이 되면(개념 확인이 붙으면 그것까지 끝난 뒤) 안 낸 다음 문항으로 넘어간다.
 * 이미 낸 문항을 다시 제출할 때는 머문다. 모두 냈으면 그대로 두고 최종 제출 버튼이 보인다.
 */
export function useAutoAdvance(
  questions: StudentQuestion[],
  answers: Record<number, AnswerState> | undefined,
  index: number,
  go: (index: number) => void,
) {
  const qid = questions[index]?.seq
  const status = qid == null ? undefined : answers?.[qid]?.status
  const seen = useRef<{ qid: number | undefined; status: string | undefined }>({ qid, status })

  useEffect(() => {
    const before = seen.current
    seen.current = { qid, status }
    if (!answers || before.qid !== qid || before.status === 'SUBMITTED' || status !== 'SUBMITTED') return
    const next = nextUnsubmitted(questions, answers, index)
    if (next !== null) go(next)
  }, [questions, answers, index, qid, status, go])
}
