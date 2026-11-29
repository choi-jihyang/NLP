import asyncio

from app.classifier.base import ClassificationResult, Classifier
from app.leak_guard.base import LeakCheckResult, LeakGuard
from app.leak_guard.module import ModuleLeakGuard
from app.llm.mock import MockProvider
from app.schemas.chat import ChatTurn
from app.services import chat_service
from app.services.policy import CHOICE_TEXT, OFFER_CHOICES_REPLY, HelpChoice, ResponseMode
from app.services.prompt_builder import FIXED_RULES

GUARD = ModuleLeakGuard("thinkguard_nlp.leak:check_leak")


class FixedClassifier(Classifier):
    def __init__(self, **kw):
        base = dict(
            is_learning_context=True,
            requests_complete_answer=False,
            has_self_attempt_evidence=False,
            uncertain=False,
            confidence=0.9,
        )
        self._result = ClassificationResult(**(base | kw))

    async def classify(self, message, history):
        return self._result


def run(classifier, llm, message="정답 알려줘", history=None, choice=None, context=None):
    return asyncio.run(
        chat_service.reply(message, history or [], "기본 프롬프트", classifier, llm, GUARD,
                           choice=choice, context=context)
    )


def test_hint_only_calls_llm_with_fixed_rules_and_directive():
    llm = MockProvider()
    out = run(FixedClassifier(requests_complete_answer=True), llm, choice=HelpChoice.FIRST_HINT)

    assert out.mode is ResponseMode.HINT_ONLY
    assert out.used_llm
    assert out.text == llm.reply
    system, messages = llm.calls[0]
    assert system.startswith(FIXED_RULES)
    assert "기본 프롬프트" in system
    assert "힌트만" in system
    assert messages[0] == ChatTurn(role="student", content="정답 알려줘")


def test_choice_reaches_llm_as_conversation_not_only_original_request():
    """원래 요청만 보내면 qwen3가 거절 문구만 되풀이했다 (6/6). 고른 방식까지 대화로 넘긴다."""
    llm = MockProvider()
    history = [ChatTurn(role="student", content="문제 읽었어요")]
    asking = FixedClassifier(requests_complete_answer=True)
    run(asking, llm, "코드 전체 짜주세요", history, choice=HelpChoice.FIRST_HINT)
    _, messages = llm.calls[0]
    assert messages == [
        *history,
        ChatTurn(role="student", content="코드 전체 짜주세요"),
        ChatTurn(role="assistant", content=OFFER_CHOICES_REPLY),
        ChatTurn(role="student", content=CHOICE_TEXT[HelpChoice.FIRST_HINT]),
    ]


def test_history_is_passed_to_llm_before_new_message():
    llm = MockProvider()
    history = [ChatTurn(role="student", content="x=3 까지 했어요"), ChatTurn(role="assistant", content="좋아요")]
    run(FixedClassifier(has_self_attempt_evidence=True), llm, "다음은요?", history)
    _, messages = llm.calls[0]
    assert messages[:2] == history
    assert messages[2].content == "다음은요?"


def test_uncertain_skips_llm():
    llm = MockProvider()
    out = run(FixedClassifier(uncertain=True), llm)
    assert out.mode is ResponseMode.ASK_ATTEMPT
    assert not out.used_llm
    assert llm.calls == []


def test_empty_llm_reply_falls_back_to_fixed_message():
    from app.services.policy import ASK_ATTEMPT_REPLY

    llm = MockProvider(reply="   ")
    out = run(FixedClassifier(requests_complete_answer=True), llm, choice=HelpChoice.FIRST_HINT)
    assert out.used_llm
    assert out.text == ASK_ATTEMPT_REPLY


class RecordingGuard(LeakGuard):
    def __init__(self):
        self.calls: list[tuple[str, list[ChatTurn]]] = []

    async def check(self, reply, history):
        self.calls.append((reply, list(history)))
        return LeakCheckResult(leaked=False)


def test_leak_guard_receives_current_student_message():
    """학생이 보낸 빈칸과 비교할 수 있도록 누출 검사에는 이번 학생 메시지까지 넘긴다."""
    guard = RecordingGuard()
    history = [ChatTurn(role="student", content="x=3 까지 했어요"), ChatTurn(role="assistant", content="좋아요")]
    classifier = FixedClassifier(has_self_attempt_evidence=True)
    asyncio.run(chat_service.reply("다음은요?", history, "", classifier, MockProvider(), guard))
    draft, checked = guard.calls[0]
    assert draft == MockProvider.DEFAULT_REPLY
    assert checked == [*history, ChatTurn(role="student", content="다음은요?")]


def test_complete_answer_without_choice_offers_choices_without_llm():
    from app.services.policy import OFFER_CHOICES_REPLY

    llm = MockProvider()
    out = run(FixedClassifier(requests_complete_answer=True), llm)
    assert out.mode is ResponseMode.OFFER_CHOICES
    assert out.text == OFFER_CHOICES_REPLY
    assert not out.used_llm
    assert llm.calls == []


def test_context_builds_system_prompt_from_policy():
    from app.schemas.ai_policy import AiPolicy
    from app.services.prompt_builder import PromptContext

    llm = MockProvider()
    ctx = PromptContext(policy=AiPolicy(), description="2진수 변환기", protected_values=["1010"])
    run(FixedClassifier(has_self_attempt_evidence=True), llm, context=ctx)
    system, _ = llm.calls[0]
    assert system.startswith(FIXED_RULES)
    assert "기본 프롬프트" not in system
    assert "<과제 설명>" in system and "1010" in system


def test_reply_with_an_answer_value_is_blocked():
    from app.schemas.ai_policy import AiPolicy
    from app.services.prompt_builder import PromptContext

    ctx = PromptContext(policy=AiPolicy(), protected_values=["0110"], answer_values=["1101"])
    for draft in ("출력 결과는 1101입니다.", "n이 6이면 0110이 나와요."):
        out = run(FixedClassifier(), MockProvider(draft), "이거 실행하면 뭐 나와?", context=ctx)
        assert out.leak_blocked and out.leak_reasons == ("answer_value",), draft
        assert "1101" not in out.text and "0110" not in out.text
