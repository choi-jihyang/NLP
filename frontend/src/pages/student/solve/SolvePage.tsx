import { useQuery } from '@tanstack/react-query'
import { useCallback, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'

import { LANGUAGE_LABEL } from '../../../api/client'
import { getStudentAssignment, type AnswerState } from '../../../api/submissions'
import { formatDue } from '../../../components/format'
import { PageHead } from '../../../components/PageHead'
import { QueryState } from '../../../components/QueryState'
import { useChat } from '../../../hooks/useChat'
import { usePasteLog } from '../../../hooks/usePasteLog'
import { useSubmission } from '../../../hooks/useSubmission'
import ChatPanel from './ChatPanel'
import DemoResetButton from './DemoResetButton'
import { chatLock } from './chatLock'
import QuestionCard from './QuestionCard'
import QuestionNav from './QuestionNav'
import StepActions from './StepActions'
import { nextUnsubmitted, useAutoAdvance } from './useAutoAdvance'

/** 학생: 과제 풀이 (왼쪽 문항 · 오른쪽 학습 AI) */
export default function SolvePage() {
  const assignmentId = Number(useParams().assignmentId)
  const [params, setParams] = useSearchParams()
  const [drafts, setDrafts] = useState<Record<number, string>>({})
  const [debug, setDebug] = useState(false)

  const assignment = useQuery({ queryKey: ['student-assignment', assignmentId], queryFn: () => getStudentAssignment(assignmentId) })
  const { submission, query, submit, conceptCheck, cancelCheck, finalize, reset, run } = useSubmission(assignmentId)

  const questions = assignment.data?.questions ?? []
  // 주소에 문항이 없으면(이어서 풀기) 아직 안 낸 첫 문항부터. 모두 냈으면 첫 문항
  const firstOpen = questions.findIndex((x) => submission?.answers[x.seq]?.status !== 'SUBMITTED')
  const asked = params.get('q')
  const index = Math.min(asked === null ? Math.max(firstOpen, 0) : Number(asked) || 0, Math.max(questions.length - 1, 0))
  const q = questions[index]
  const qid = q?.seq ?? null
  const { chat, send } = useChat(assignmentId, qid)
  const paste = usePasteLog(qid, assignment.data?.external_signal_enabled ?? false)
  const go = useCallback((i: number) => setParams({ q: String(i) }, { replace: true }), [setParams])
  useAutoAdvance(questions, submission?.answers, index, go)

  if (!assignment.data || !submission || !q || qid == null) {
    return (
      <main className="wrap page">
        <QueryState isPending={assignment.isPending || query.isPending} error={assignment.error ?? query.error} />
      </main>
    )
  }
  const a = assignment.data
  // 아직 손대지 않은 문항은 서버에 답이 없다 → 시작 코드로 시작하는 빈 답
  const answer: AnswerState = submission.answers[qid] ?? {
    question_id: qid, content: '', status: 'DRAFT', submitted_at: null, submit_count: 0, hint_step: 0, concept_check: null,
  }
  const draft = drafts[qid] ?? (answer.content || q.starter_code)
  const busy = submit.isPending || conceptCheck.isPending || cancelCheck.isPending || finalize.isPending || run.isPending || reset.isPending
  const submittedCount = questions.filter((x) => submission.answers[x.seq]?.status === 'SUBMITTED').length
  const finalized = submission.finalized
  const last = index === questions.length - 1
  const target = last ? nextUnsubmitted(questions, submission.answers, index) : index + 1
  const next = target === null ? null : { label: last ? '안 낸 문항으로 →' : '다음 문항 →', onGo: () => go(target) }

  return (
    <>
      <PageHead
        back={{ to: '/student/classes', label: '내 과제' }}
        title={a.title}
        sub={`${a.course} · ${LANGUAGE_LABEL[a.language]} · 마감 ${formatDue(a.due_at)}`}
        actions={submission.demo && !submission.results_released && (
          <DemoResetButton
            busy={busy}
            onReset={() => reset.mutate(undefined, { onSuccess: () => { setDrafts({}); go(0) } })}
          />
        )}
      >
        <QuestionNav
          questions={questions}
          answers={submission.answers}
          current={index}
          onSelect={go}
        />
      </PageHead>
      <main className="wrap page">
      <div className="split">
        <QuestionCard
          key={qid}
          index={index}
          question={q}
          answer={answer}
          draft={draft}
          finalized={finalized}
          busy={busy}
          onDraftChange={(value) => setDrafts((d) => ({ ...d, [qid]: value }))}
          onRun={(code) => run.mutateAsync({ questionId: qid, value: code })}
          onSubmit={(value) => submit.mutate({ questionId: qid, value })}
          onConceptAnswer={(body) => conceptCheck.mutate({ questionId: qid, body })}
          onConceptCancel={() => cancelCheck.mutate(qid)}
          onPaste={paste}
          recordsPaste={a.external_signal_enabled}
          footer={
            <StepActions
              assignmentId={assignmentId}
              next={next}
              allDone={submittedCount === questions.length}
              finalized={finalized}
              busy={busy}
              onFinalize={() => finalize.mutate()}
            />
          }
        />
        <ChatPanel
          index={index}
          chat={chat}
          modeLabel={a.hint_mode_label}
          earned={a.hint_mode === 'EARNED'}
          lock={chatLock(q, answer, finalized)}
          sending={send.isPending}
          debug={debug}
          onDebugChange={setDebug}
          onSend={(body) => send.mutate(body)}
          onPaste={paste('CHAT')}
        />
      </div>
      {(submit.error || conceptCheck.error || finalize.error || reset.error || send.error) && (
        <p className="error-text">{(submit.error ?? conceptCheck.error ?? finalize.error ?? reset.error ?? send.error)?.message}</p>
      )}
      </main>
    </>
  )
}
