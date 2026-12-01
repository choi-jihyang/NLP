type Props = {
  busy: boolean
  onReset: () => void
}

/** 시연용: 같은 학생으로 과제를 처음부터 다시 풀어 보이기 위한 초기화 버튼 */
export default function DemoResetButton({ busy, onReset }: Props) {
  const confirmReset = () => {
    if (window.confirm('이 과제에서 낸 답과 AI 대화, 이해 확인이 모두 지워져요. 처음부터 다시 할까요?')) onReset()
  }
  return (
    <button className="btn" disabled={busy} onClick={confirmReset}>처음부터 다시 (시연용)</button>
  )
}
