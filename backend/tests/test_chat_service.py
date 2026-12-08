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


def _value_ctx():
    from app.schemas.ai_policy import AiPolicy
    from app.services.prompt_builder import PromptContext

    return PromptContext(policy=AiPolicy(), answer_values=["1101"])


def test_value_the_student_already_wrote_is_not_blocked():
    """학생이 1101까지 구했다고 말해도 매번 막혀 힌트가 진행되지 않았다 (develop 30b37fd, 3/3)."""
    draft = "1101까지 구하셨네요. 이제 i마다 (n >> i) & 1을 확인해 보세요."
    out = run(FixedClassifier(has_self_attempt_evidence=True), MockProvider(draft),
              "13 2진수로 변환하면 1101 까지 했어", context=_value_ctx())
    assert not out.leak_blocked and out.text == draft


def test_value_from_an_earlier_student_turn_is_not_blocked():
    history = [ChatTurn(role="student", content="13을 2진수로 바꾸면 1 1 0 1"),
               ChatTurn(role="assistant", content="좋아요. 반복문을 따라가 볼까요?")]
    draft = "1101을 구하셨으니 i=3일 때 (n >> 3) & 1부터 계산해 보세요."
    out = run(FixedClassifier(), MockProvider(draft), "다음은요?", history, context=_value_ctx())
    assert not out.leak_blocked


def test_value_the_student_never_wrote_is_still_blocked():
    out = run(FixedClassifier(), MockProvider("출력은 1101이에요."), "이거 실행하면 뭐 나와?",
              context=_value_ctx())
    assert out.leak_blocked and out.leak_reasons == ("answer_value",)


def test_value_only_in_an_earlier_ai_turn_is_still_blocked():
    """AI 턴에 나온 값은 학생이 구한 근거가 아니다 (I4와 같은 원리)."""
    history = [ChatTurn(role="student", content="모르겠어요"),
               ChatTurn(role="assistant", content="1101처럼 4자리가 나와요.")]
    out = run(FixedClassifier(), MockProvider("네, 1101이 나와요."), "그래서 뭐가 나와?", history,
              context=_value_ctx())
    assert out.leak_blocked and out.leak_reasons == ("answer_value",)


def test_confirming_the_student_guess_is_blocked():
    """찍어서 물어도 맞다고 확인해 주면 정답 판정 도구가 된다."""
    for draft in ("네, 1101이 정답이에요.", "1101 맞아요!", "1101은 틀렸어요."):
        out = run(FixedClassifier(), MockProvider(draft), "답 1101 맞아?", context=_value_ctx())
        assert out.leak_blocked and out.leak_reasons == ("answer_confirm",), draft


def test_how_to_check_the_value_yourself_is_not_a_confirmation():
    draft = "1101이 맞는지는 i=3부터 0까지 (n >> i) & 1을 하나씩 계산해 직접 확인해 보세요."
    out = run(FixedClassifier(), MockProvider(draft), "답 1101 맞아?", context=_value_ctx())
    assert not out.leak_blocked


def test_blocked_attempt_gets_self_check_guidance_instead_of_the_same_refusal():
    from app.services.policy import LEAK_BLOCKED_REPLY, SELF_CHECK_REPLY

    out = run(FixedClassifier(has_self_attempt_evidence=True), MockProvider("네, 1101이 정답이에요."),
              "1101 까지 했어 맞아?", context=_value_ctx())
    assert out.leak_blocked and out.text == SELF_CHECK_REPLY != LEAK_BLOCKED_REPLY
    out = run(FixedClassifier(), MockProvider("출력은 1101이에요."), "뭐 나와?", context=_value_ctx())
    assert out.text == LEAK_BLOCKED_REPLY


def test_fixed_rules_forbid_judging_the_final_answer_only():
    assert "최종 답" in FIXED_RULES and "판정하지 않는다" in FIXED_RULES
    assert "중간 추론" in FIXED_RULES  # 개념 · 중간 추론 확인은 해 줘도 된다


def test_confirming_the_students_own_reasoning_is_allowed():
    """학생이 AI 설명을 바탕으로 추론한 것("인덱스1이면 3?")을 확인해 주는 건 막지 않는다.
    값이 과제 정답 값이면 정답 값 검사(answer_confirm)가 따로 막는다."""
    for draft in ("네, 3이 맞아요. 이제 다음 줄을 볼까요?", "아니요, 인덱스는 0부터라서 다시 세어 보세요."):
        out = run(FixedClassifier(has_self_attempt_evidence=True), MockProvider(draft), "인덱스1이면 3?")
        assert not out.leak_blocked and out.text == draft

def test_answering_a_concept_check_is_not_a_judgment():
    """개념 확인("~인가?")에 개념으로 답하는 건 정답 판정이 아니다."""
    draft = "아니요, C 배열은 인덱스 0이 첫 번째 원소예요."
    out = run(FixedClassifier(has_self_attempt_evidence=True), MockProvider(draft), "인덱스1이 맨처음건가?")
    assert not out.leak_blocked


class PrefillRecorder(MockProvider):
    def __init__(self):
        super().__init__()
        self.prefills: list[tuple[str, list[ChatTurn]]] = []

    async def prefill(self, system_prompt, messages):
        self.prefills.append((system_prompt, list(messages)))


async def _reply_then_let_background_run(llm, message, history, choice=None):
    out = await chat_service.reply(message, history, "기본 프롬프트", FixedClassifier(requests_complete_answer=True),
                                   llm, GUARD, choice=choice)
    await asyncio.sleep(0)
    return out


def test_offer_choices_prefills_the_first_hint_request():
    """첫 버튼이 약 7초 걸렸다(문제마다 프롬프트 약 1,050토큰을 처음부터 계산). 메뉴를 보여 주는 동안
    '첫 힌트만 받기'를 눌렀을 때와 같은 요청을 미리 계산해 두면 버튼을 누를 때 앞부분을 다시 쓴다."""
    llm = PrefillRecorder()
    history = [ChatTurn(role="student", content="문제 읽었어요")]
    out = asyncio.run(_reply_then_let_background_run(llm, "코드 전체 짜주세요", history))
    assert out.mode is ResponseMode.OFFER_CHOICES and not out.used_llm
    assert llm.calls == []  # 답은 만들지 않는다

    clicked = PrefillRecorder()
    asyncio.run(_reply_then_let_background_run(clicked, "코드 전체 짜주세요", history, HelpChoice.FIRST_HINT))
    assert llm.prefills == clicked.calls  # 버튼을 눌렀을 때 보낼 요청과 똑같다


def test_other_fixed_replies_do_not_prefill():
    llm = PrefillRecorder()
    asyncio.run(chat_service.reply("점심 뭐 먹지", [], "기본 프롬프트", FixedClassifier(is_learning_context=False),
                                   llm, GUARD))
    assert llm.prefills == []


def test_prefill_failure_does_not_break_the_menu():
    class Broken(MockProvider):
        async def prefill(self, system_prompt, messages):
            raise RuntimeError("Ollama 꺼짐")

    out = asyncio.run(_reply_then_let_background_run(Broken(), "코드 전체 짜주세요", []))
    assert out.text == OFFER_CHOICES_REPLY
