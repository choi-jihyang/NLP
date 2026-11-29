import { useState } from 'react'
import { Link } from 'react-router-dom'

type Props = {
  assignmentId: number
  /** 다음 문항 버튼 문구와 이동 위치. 갈 곳이 없으면 null */
  next: { label: string; onGo: () => void } | null
  allDone: boolean
  finalized: boolean
  busy: boolean
  onFinalize: () => void
}

/** 문항 아래 버튼 자리: 다음 문항 → (모두 내면) 최종 제출 → (최종 제출 뒤) 이해 확인으로 */
export default function StepActions({ assignmentId, next, allDone, finalized, busy, onFinalize }: Props) {
  const [confirming, setConfirming] = useState(false)

  if (finalized) {
    return (
      <div className="spread">
        <span className="note">최종 제출했어요. 결과는 교수자가 공개하면 볼 수 있어요.</span>
        <Link className="btn primary" to={`/student/assignments/${assignmentId}/check`}>이해 확인으로 →</Link>
      </div>
    )
  }
  if (allDone && confirming) {
    return (
      <div className="boxed stack" style={{ gap: 8 }}>
        <b>최종 제출할까요?</b>
        <span className="note">최종 제출하면 답을 더 고칠 수 없고 AI 도움도 닫혀요. 이어서 AI 없이 짧은 이해 확인(3~5분)을 해요.</span>
        <div className="row">
          <button className="btn primary" disabled={busy} onClick={onFinalize}>최종 제출</button>
          <button className="btn" disabled={busy} onClick={() => setConfirming(false)}>더 고칠래요</button>
        </div>
      </div>
    )
  }
  if (allDone) {
    return (
      <div className="spread">
        <span className="note">모든 문항을 냈어요. 최종 제출 전까지 고쳐서 다시 낼 수 있어요.</span>
        <button className="btn primary" onClick={() => setConfirming(true)}>최종 제출</button>
      </div>
    )
  }
  if (!next) return null
  return (
    <div className="row" style={{ justifyContent: 'flex-end' }}>
      <button className="btn" onClick={next.onGo}>{next.label}</button>
    </div>
  )
}
