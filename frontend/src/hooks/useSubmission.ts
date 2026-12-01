import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  answerConceptCheck,
  cancelConceptCheck,
  finalizeSubmission,
  getMySubmission,
  resetMySubmission,
  runPublicTests,
  submitAnswer,
  type ConceptReply,
  type Submission,
} from '../api/submissions'

type Target = { questionId: number; value: string }

/** 내 제출 상태와 제출·개념 확인·최종 제출 동작 */
export function useSubmission(assignmentId: number) {
  const client = useQueryClient()
  const key = ['submission', assignmentId]
  const query = useQuery({ queryKey: key, queryFn: () => getMySubmission(assignmentId) })
  const onSuccess = (data: Submission) => {
    client.setQueryData(key, data)
    void client.invalidateQueries({ queryKey: ['my-classes'] })
  }

  const submit = useMutation({ mutationFn: (t: Target) => submitAnswer(assignmentId, t.questionId, t.value), onSuccess })
  const conceptCheck = useMutation({
    mutationFn: (t: { questionId: number; body: ConceptReply }) => answerConceptCheck(assignmentId, t.questionId, t.body),
    onSuccess,
  })
  const cancelCheck = useMutation({ mutationFn: (questionId: number) => cancelConceptCheck(assignmentId, questionId), onSuccess })
  const finalize = useMutation({ mutationFn: () => finalizeSubmission(assignmentId), onSuccess })
  // 시연용 초기화: 대화 · 이해 확인 등 이 과제에 딸린 캐시를 모두 새로 받는다
  const reset = useMutation({
    mutationFn: () => resetMySubmission(assignmentId),
    onSuccess: (data: Submission) => {
      client.setQueryData(key, data)
      void client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'submission' })
    },
  })
  const run = useMutation({ mutationFn: (t: Target) => runPublicTests(assignmentId, t.questionId, t.value) })

  return { submission: query.data, query, submit, conceptCheck, cancelCheck, finalize, reset, run }
}
