import type { AssignmentReport } from '../../../api/reports'

type Props = { supplements: AssignmentReport['supplements'] }

/** 다음 수업 보충 제안: 오답률 30% 이상 문항마다 문항 번호 · 오답률 · 문항 제목 (12/1) */
export default function MistakeSection({ supplements }: Props) {
  return (
    <section className="panel sec">
      <h3>다음 수업 보충 제안</h3>
      {supplements.length === 0 ? (
        <p className="note">오답률이 30% 이상인 문항이 없어요.</p>
      ) : (
        supplements.map((s) => (
          <div className="stack" style={{ gap: 4 }} key={s.question_index}>
            <div className="row">
              <b>문항 {s.question_index + 1}</b>
              <span className="chip bad">오답률 {s.rate}%</span>
            </div>
            <p>{s.summary}</p>
          </div>
        ))
      )}
    </section>
  )
}
