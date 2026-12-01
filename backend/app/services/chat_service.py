"""학생 메시지 한 건을 처리하는 흐름: 분류 → 정책 → 프롬프트 → LLM → 누출 검사.

사용량 확인과 대화 저장은 DB 모델이 생기면 이 앞뒤에 붙는다.
"""

from dataclasses import dataclass

import httpx

from app.classifier.base import ClassificationResult, Classifier
from app.core.errors import AppError, ErrorCode
from app.leak_guard.answer_values import check_answer_values
from app.leak_guard.base import LeakGuard
from app.llm.base import LLMProvider
from app.schemas.chat import ChatTurn
from app.services import policy, prompt_builder


@dataclass(frozen=True)
class ChatReply:
    text: str
    mode: policy.ResponseMode
    classification: ClassificationResult
    used_llm: bool
    leak_blocked: bool = False
    """누출 검사가 LLM 답변을 막았는가 (막히면 text는 LEAK_BLOCKED_REPLY)"""
    blocked_draft: str | None = None
    """막힌 LLM 답변 원문. 교수자 기록·시연용이며 학생에게 보내지 않는다"""
    leak_reasons: tuple[str, ...] = ()


async def reply(
    message: str,
    history: list[ChatTurn],
    base_prompt: str,
    classifier: Classifier,
    llm: LLMProvider,
    leak_guard: LeakGuard,
    min_confidence: float = 0.5,
    choice: policy.HelpChoice | None = None,
    context: prompt_builder.PromptContext | None = None,
) -> ChatReply:
    """`context`가 있으면 build_from_config로, 없으면 base_prompt로 시스템 프롬프트를 만든다."""
    try:
        result = await classifier.classify(message, history)
    except httpx.HTTPError as exc:  # http 분류기 서버가 꺼져 있거나 오류
        raise AppError(ErrorCode.CLASSIFIER_UNAVAILABLE) from exc
    decision = policy.decide(result, min_confidence, choice)

    if decision.fixed_reply is not None:
        return ChatReply(decision.fixed_reply, decision.mode, result, used_llm=False)

    if context is not None:
        system = prompt_builder.build_from_config(context, decision.directive)
    else:
        system = prompt_builder.compose(base_prompt, decision.directive)
    turns = [*history, ChatTurn(role="student", content=message)]
    if choice is not None:
        # 원래 요청만 넘기면 LLM이 거절 문구만 되풀이한다. 도움 방식을 고른 대화까지 그대로 넘긴다
        turns += [ChatTurn(role="assistant", content=policy.OFFER_CHOICES_REPLY),
                  ChatTurn(role="student", content=policy.CHOICE_TEXT[choice])]
    try:
        draft = await llm.generate(system, turns)
    except httpx.HTTPError as exc:  # Ollama가 꺼져 있거나 시간 초과
        raise AppError(ErrorCode.LLM_UNAVAILABLE) from exc
    if not draft.strip():
        # 생각 태그만 내거나 빈 답을 내면 학생에게 빈 말풍선 대신 시도를 묻는 고정 문구를 보낸다
        return ChatReply(policy.ASK_ATTEMPT_REPLY, decision.mode, result, used_llm=True)

    # 마지막 필터: 프롬프트가 뚫려도 정답·완성 코드는 학생에게 가지 않는다 (모든 LLM 모드에 적용)
    check = await leak_guard.check(draft, turns)  # 이번 학생 메시지까지 넘겨 학생이 보낸 빈칸과 비교한다
    reasons = tuple(check.reasons)
    if not check.leaked and context is not None:
        # 정답 값(출력 예측 답 · 숨김 테스트 출력 등)이 그대로 있으면 막는다. 코드 모양 검사로는 못 잡는다
        values = [*context.protected_values, *context.answer_values]
        student_texts = [t.content for t in turns if t.role == "student"]
        reason = check_answer_values(draft, values, student_texts)
        reasons = (reason,) if reason else ()
    if reasons:
        # 시도한 학생에게 같은 거절 문구를 되풀이하지 않고, 구한 값을 스스로 확인하는 방법을 묻는다
        value_only = set(reasons) <= {"answer_value", "answer_confirm"}
        text = (policy.SELF_CHECK_REPLY if value_only and result.has_self_attempt_evidence
                else policy.LEAK_BLOCKED_REPLY)
        return ChatReply(
            text, decision.mode, result, used_llm=True,
            leak_blocked=True, blocked_draft=draft, leak_reasons=reasons,
        )
    return ChatReply(draft, decision.mode, result, used_llm=True)
