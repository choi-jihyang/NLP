"""분류 결과 → AI 응답 정책 분기."""

from dataclasses import dataclass

from app.classifier.base import ClassificationResult
from app.core.enums import HelpChoice, ResponseMode

__all__ = ["CHOICE_TEXT", "HelpChoice", "PolicyDecision", "ResponseMode", "decide"]

OFFER_CHOICES_REPLY = "완성된 답을 바로 받기보다, 아래에서 골라 볼래요?"
"""완성 답안 요청 + 시도 근거 없음: LLM 없이 도움 방식을 고르게 한다 (api-contract 채팅)"""
CHOICE_TEXT = {
    HelpChoice.FIRST_HINT: "첫 힌트만 받기",
    HelpChoice.FEEDBACK: "내가 짠 코드 피드백 받기",
    HelpChoice.ORIGINAL: "원래 질문 그대로 보내기",
}
"""도움 방식 버튼 문구(화면과 같음). 고른 학생 턴을 화면에 보여 줄 때와 LLM 대화에 넣을 때 쓴다"""
USAGE_LIMIT_REPLY = "이 과제에서 쓸 수 있는 AI 도움 횟수를 모두 썼어요. 지금까지 받은 힌트로 직접 풀어 보세요."
ASK_ATTEMPT_REPLY = "이미 시도한 부분이 있나요? 어디까지 풀어 봤는지 적어 주면 그다음 단계를 함께 생각해 볼게요."
OFF_TOPIC_REPLY = "지금은 과제와 관련된 질문에만 도움을 줄 수 있어요. 문항에서 막힌 부분을 알려 주세요."
LEAK_BLOCKED_REPLY = (
    "이 답변에는 정답이나 완성 코드가 들어 있어서 보여 드릴 수 없어요. "
    "직접 써 본 코드나 막힌 줄을 알려 주면 그다음 한 단계를 함께 생각해 볼게요."
)
"""누출 검사가 LLM 답변을 막았을 때 대신 보내는 답변"""
SELF_CHECK_REPLY = (
    "구한 값이 맞는지는 제가 알려 드릴 수 없어요. "
    "코드를 한 줄씩 따라가며 반복마다 변수 값과 출력을 표로 적어 보면 직접 확인할 수 있어요."
)
"""정답 값 검사가 막았지만 학생에게 시도 근거가 있을 때 보내는 답변 (같은 거절 문구 반복 방지)"""


@dataclass(frozen=True)
class PolicyDecision:
    mode: ResponseMode
    directive: str | None = None
    """LLM을 호출할 때 시스템 프롬프트 끝에 덧붙일 지시. fixed_reply가 있으면 None"""
    fixed_reply: str | None = None
    """LLM을 호출하지 않고 그대로 보낼 답변"""


_HINT_ONLY_DIRECTIVE = (
    "[이번 응답 정책: 힌트만]\n"
    "학생이 완성된 답이나 전체 풀이를 요청했지만 스스로 시도한 근거가 없다. "
    "정답·최종 값·완성 코드·전체 풀이는 절대 주지 않는다. "
    "문제를 푸는 데 필요한 개념이나 첫 단계에 대한 힌트 하나만 주고, 학생이 직접 시도해 보도록 권한다."
)
_CHOICE_DIRECTIVES: dict[HelpChoice, str] = {
    HelpChoice.FIRST_HINT: "학생은 '첫 힌트 받기'를 골랐다. 문제를 시작하는 데 필요한 첫 힌트 하나만 준다.",
    HelpChoice.FEEDBACK: (
        "학생은 '내 생각 확인받기'를 골랐다. 학생에게 지금 생각한 방법을 한두 문장으로 적어 달라고 요청하고, "
        "적은 내용이 있으면 그 내용에 대해서만 짧게 피드백한다."
    ),
    HelpChoice.ORIGINAL: (
        "학생은 '원래 요청대로'를 골랐다. 그래도 완성 답·완성 코드는 주지 않는다. "
        "왜 바로 줄 수 없는지 한 문장으로 말하고 힌트 하나만 준다."
    ),
}
_NEXT_STEP_DIRECTIVE = (
    "[이번 응답 정책: 다음 단계 안내]\n"
    "학생이 실제로 보여 준 풀이까지만 근거로 삼아, 그다음 한 단계만 안내한다. "
    "학생이 자기 생각이 맞는지 물으면 개념 확인과 다음 한 단계만 말하고, 코드 줄이나 전체 풀이 순서는 쓰지 않는다."
)


def decide(
    result: ClassificationResult, min_confidence: float = 0.5, choice: HelpChoice | None = None
) -> PolicyDecision:
    """분류 결과에 따라 응답 방식을 정한다.

    우선순위: 학습 외 대화 → 모호함 → 완성 답안 요청(시도 없음) → 일반 안내
    모호함 = uncertain, 또는 완성 답안 요청인데 confidence < min_confidence.
    학습 외 대화는 확신이 낮아도 학습 외 안내로 보낸다(되묻기 문구가 잡담에 맞지 않는다).
    완성 답안 요청 + 시도 없음: 아직 안 골랐으면 OFFER_CHOICES(LLM 없음), 골랐으면 무엇이든 HINT_ONLY (I1).
    `choice`는 그 경우에만 쓰인다. 다른 분기에서는 무시한다.
    """
    if not result.is_learning_context:
        return PolicyDecision(ResponseMode.OFF_TOPIC, fixed_reply=OFF_TOPIC_REPLY)
    # 되묻기 문구("이미 시도한 부분이 있나요?")는 답을 달라는 학생에게만 맞다. 답 요청이 아닌데 확신이 낮으면
    # 일반 안내로 보낸다 (개념 질문 "인덱스1이 맨처음건가?"가 되묻기로 갔다). 일반 안내도 정답 · 완성 코드는 막힌다.
    low_confidence = result.requests_complete_answer and result.confidence < min_confidence
    if result.uncertain or low_confidence:
        return PolicyDecision(ResponseMode.ASK_ATTEMPT, fixed_reply=ASK_ATTEMPT_REPLY)
    if result.requests_complete_answer and not result.has_self_attempt_evidence:
        if choice is None:
            return PolicyDecision(ResponseMode.OFFER_CHOICES, fixed_reply=OFFER_CHOICES_REPLY)
        return PolicyDecision(
            ResponseMode.HINT_ONLY, directive=f"{_HINT_ONLY_DIRECTIVE}\n{_CHOICE_DIRECTIVES[choice]}"
        )
    return PolicyDecision(ResponseMode.NEXT_STEP, directive=_NEXT_STEP_DIRECTIVE)
