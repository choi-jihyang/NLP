import type { MyQuestionResult } from '../../api/reports'
import { CIRCLED } from '../../components/choiceLabel'
import { CodeBlock } from '../../components/CodeBlock'

type Props = { q: MyQuestionResult }

/** 내 리포트 문항 한 개: 풀이 화면처럼 문제 · 코드를 보이고 내 답과 정답을 나란히 */
export default function ReportQuestionCard({ q }: Props) {
  const right = q.earned !== null && q.earned === q.points
  const tone = q.earned === null ? 'warn' : right ? 'good' : 'bad'
  const isCode = q.type === 'CODE' || q.type === 'PROJECT'

  return (
    <section className="panel stack" style={{ marginBottom: 16 }}>
      <div className="spread">
        <div className="row">
          <b>문항 {q.question_index + 1}</b>
          <span className="chip">{q.type_label}</span>
          {q.hint_steps > 0 && <span className="chip">힌트 {q.hint_steps}단계</span>}
        </div>
        <span className={`chip ${tone}`}>{q.earned === null ? q.result : `${q.earned} / ${q.points}점`}</span>
      </div>
      <p className="qtext">{q.prompt}</p>
      <CodeBlock code={q.code} />

      {q.type === 'MULTIPLE_CHOICE' && (
        <div className="choices">
          {q.choices.map((c, i) => {
            const mine = q.my_answer === String(i)
            const correct = q.correct_choice === i
            return (
              <div key={c + i} className={`choice report-choice${correct ? ' correct' : mine ? ' wrong' : ''}`}>
                <span className="mono">{CIRCLED[i]} {c}</span>
                <span className="row" style={{ gap: 4, marginLeft: 'auto' }}>
                  {mine && <span className="chip">내 답</span>}
                  {correct && <span className="chip good">정답</span>}
                </span>
              </div>
            )
          })}
        </div>
      )}

      {q.type === 'SHORT_ANSWER' && (
        <div className="grid g2">
          <div className="boxed stack" style={{ gap: 4 }}>
            <span className="label">내 답</span>
            <span className="mono">{q.my_answer || '미제출'}</span>
          </div>
          <div className="boxed stack" style={{ gap: 4 }}>
            <span className="label">정답</span>
            <span className="mono">{q.correct_answer}</span>
          </div>
        </div>
      )}

      {isCode && (
        <>
          <span className="label">내 코드 · {q.result}</span>
          {q.my_answer ? <CodeBlock code={q.my_answer} /> : <p className="note">미제출</p>}
          {q.type === 'CODE' && (
            <>
              <span className="label">모범 답안</span>
              {q.correct_answer.includes('\n') ? <CodeBlock code={q.correct_answer} /> : <p className="note">{q.correct_answer}</p>}
            </>
          )}
        </>
      )}
      {q.feedback && <div className="status wait">교수자 피드백: {q.feedback}</div>}
    </section>
  )
}
