"""학생 메시지 한 건을 처리하는 흐름: 분류 → 정책 → 프롬프트 → LLM → 누출 검사.

사용량 확인과 대화 저장은 DB 모델이 생기면 이 앞뒤에 붙는다.
"""

import asyncio
import logging
from dataclasses import dataclass

import httpx

from app.classifier.base import ClassificationResult, Classifier
from app.core.errors import AppError, ErrorCode
from app.leak_guard.answer_values import check_answer_values
from app.leak_guard.base import LeakGuard
from app.llm.base import LLMProvider
from app.schemas.chat import ChatTurn
from app.services import policy, prompt_builder

logger = logging.getLogger(__name__)

_PREFILL_CHOICE = policy.HelpChoice.FIRST_HINT
"""메뉴가 뜰 때 미리 계산해 둘 버튼. 다른 버튼도 시스템 프롬프트 앞부분(고정 규칙 ~ 정답 값)은 같이 다시 쓴다"""
_background: set[asyncio.Task] = set()
"""실행 중인 미리 계산 작업. 참조를 들고 있어야 끝나기 전에 사라지지 않는다"""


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
        if decision.mode is policy.ResponseMode.OFFER_CHOICES:
            # 학생이 버튼을 고르는 동안 '첫 힌트만 받기' 요청의 프롬프트를 미리 읽혀 둔다 (첫 버튼 약 7초)
            hint = policy.decide(result, min_confidence, _PREFILL_CHOICE)
            ahead = _llm_request(hint.directive, message, history, base_prompt, context, _PREFILL_CHOICE)
            _start_prefill(llm, *ahead)
        return ChatReply(decision.fixed_reply, decision.mode, result, used_llm=False)

    system, turns = _llm_request(decision.directive, message, history, base_prompt, context, choice)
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


def _llm_request(
    directive: str | None,
    message: str,
    history: list[ChatTurn],
    base_prompt: str,
    context: prompt_builder.PromptContext | None,
    choice: policy.HelpChoice | None,
) -> tuple[str, list[ChatTurn]]:
    """LLM에 보낼 시스템 프롬프트와 대화. 미리 계산과 실제 요청이 같은 함수를 써야 캐시가 맞는다."""
    if context is not None:
        system = prompt_builder.build_from_config(context, directive)
    else:
        system = prompt_builder.compose(base_prompt, directive)
    turns = [*history, ChatTurn(role="student", content=message)]
    if choice is not None:
        # 원래 요청만 넘기면 LLM이 거절 문구만 되풀이한다. 도움 방식을 고른 대화까지 그대로 넘긴다
        turns += [ChatTurn(role="assistant", content=policy.OFFER_CHOICES_REPLY),
                  ChatTurn(role="student", content=policy.CHOICE_TEXT[choice])]
    return system, turns


def _start_prefill(llm: LLMProvider, system: str, turns: list[ChatTurn]) -> None:
    """미리 계산은 답을 기다리지 않고 뒤에서 돌린다. 실패해도 메뉴 응답에는 영향이 없다."""

    async def run() -> None:
        try:
            await llm.prefill(system, turns)
        except Exception:  # 미리 계산은 덤이다. 어떤 오류든 학생 응답을 막지 않는다
            logger.warning("LLM 미리 계산 실패", exc_info=True)

    task = asyncio.get_running_loop().create_task(run())
    _background.add(task)
    task.add_done_callback(_background.discard)
