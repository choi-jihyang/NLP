import type { QuestionStat } from '../../../api/reports'

type Props = { stats: QuestionStat[]; empty?: boolean }

/** 힌트 단계별 색 — 0단계(힌트 없음)부터 최대 단계까지 */
const STEP_CLASS = ['s0', 's1', 's2', 's3']

/** 문항별 정답률 · AI에 질문한 학생 비율 · 힌트 단계별 학생 수(누적 막대) */
export default function QuestionStatsTable({ stats, empty = false }: Props) {
  const steps = stats[0]?.hint_counts.length ?? 1
  return (
    <section className="panel sec">
      <div className="spread">
        <h3>문항별 정답률</h3>
        <div className="legend">
          {Array.from({ length: steps }, (_, i) => (
            <span key={i}><i className={`hint-${STEP_CLASS[i] ?? 's3'}`} />힌트 {i}단계</span>
          ))}
        </div>
      </div>
      <p className="note">AI 질문은 최종 제출한 학생 중 그 문항에서 AI에게 한 번이라도 물어본 비율이에요. 막대는 받은 힌트 단계별 학생 수예요.</p>
      <div className="tbl">
        <table>
          <thead>
            <tr><th>문항</th><th>유형</th><th>정답률</th><th>AI 질문</th><th style={{ width: '40%' }}>힌트 단계</th></tr>
          </thead>
          <tbody>
            {stats.map((s) => {
              const total = s.hint_counts.reduce((a, b) => a + b, 0)
              return (
                <tr key={s.question_index}>
                  <td className="num">{s.question_index + 1}</td>
                  <td>{s.type_label}</td>
                  <td className="num">{empty ? '—' : `${s.correct_rate}%`}</td>
                  <td className="num">{empty ? '—' : `${s.ai_used_rate}%`}</td>
                  <td>
                    {empty || total === 0 ? '—' : (
                      <div className="hint-bar" aria-label={s.hint_counts.map((n, i) => `${i}단계 ${n}명`).join(', ')}>
                        {s.hint_counts.map((n, i) => n > 0 && (
                          <i key={i} className={`hint-${STEP_CLASS[i] ?? 's3'}`} style={{ width: `${(100 * n) / total}%` }}
                            title={`힌트 ${i}단계 ${n}명`}>{n}명</i>
                        ))}
                      </div>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
