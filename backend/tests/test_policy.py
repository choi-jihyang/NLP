import pytest

from app.classifier.base import ClassificationResult
from app.services.policy import ASK_ATTEMPT_REPLY, OFFER_CHOICES_REPLY, HelpChoice, ResponseMode, decide


def result(**kw) -> ClassificationResult:
    base = dict(
        is_learning_context=True,
        requests_complete_answer=False,
        has_self_attempt_evidence=False,
        uncertain=False,
        confidence=0.9,
    )
    return ClassificationResult(**(base | kw))


def test_complete_answer_without_attempt_offers_choices_without_llm():
    d = decide(result(requests_complete_answer=True))
    assert d.mode is ResponseMode.OFFER_CHOICES
    assert d.fixed_reply == OFFER_CHOICES_REPLY
    assert d.directive is None


@pytest.mark.parametrize("choice", list(HelpChoice))
def test_any_choice_stays_hint_only(choice):
    """I1: 무엇을 골라도(ORIGINAL 포함) 정책은 힌트만."""
    d = decide(result(requests_complete_answer=True), choice=choice)
    assert d.mode is ResponseMode.HINT_ONLY
    assert d.fixed_reply is None
    assert "정답" in d.directive and "힌트만" in d.directive


def test_choice_is_ignored_outside_answer_request():
    assert decide(result(), choice=HelpChoice.ORIGINAL).mode is ResponseMode.NEXT_STEP
    assert decide(result(uncertain=True), choice=HelpChoice.ORIGINAL).mode is ResponseMode.ASK_ATTEMPT


def test_modes_are_uppercase_strings():
    assert {m.value for m in ResponseMode} == {
        "NEXT_STEP", "HINT_ONLY", "ASK_ATTEMPT", "OFF_TOPIC", "USAGE_LIMIT", "OFFER_CHOICES",
    }


def test_complete_answer_with_attempt_gets_next_step():
    d = decide(result(requests_complete_answer=True, has_self_attempt_evidence=True))
    assert d.mode is ResponseMode.NEXT_STEP


def test_uncertain_asks_about_attempt_without_llm():
    d = decide(result(uncertain=True))
    assert d.mode is ResponseMode.ASK_ATTEMPT
    assert d.fixed_reply == ASK_ATTEMPT_REPLY
    assert d.directive is None


def test_low_confidence_answer_request_is_treated_as_uncertain():
    asking = dict(requests_complete_answer=True)
    assert decide(result(confidence=0.4, **asking), min_confidence=0.5).mode is ResponseMode.ASK_ATTEMPT
    assert decide(result(confidence=0.5, **asking), min_confidence=0.5).mode is ResponseMode.OFFER_CHOICES
    assert decide(result(confidence=0.3, **asking)).mode is ResponseMode.ASK_ATTEMPT


def test_low_confidence_without_answer_request_gets_next_step():
    """되묻기 문구("이미 시도한 부분이 있나요?")는 답을 달라는 학생에게만 맞다. 개념 질문
    "인덱스1이 맨처음건가?"가 되묻기로 갔다 (develop b16aec5, 문항 1). 답 요청이 없으면 일반 안내로 보낸다."""
    d = decide(result(confidence=0.3))
    assert d.mode is ResponseMode.NEXT_STEP and d.fixed_reply is None


def test_uncertain_wins_over_answer_request():
    d = decide(result(requests_complete_answer=True, uncertain=True))
    assert d.mode is ResponseMode.ASK_ATTEMPT


def test_off_topic_redirects_without_llm():
    d = decide(result(is_learning_context=False))
    assert d.mode is ResponseMode.OFF_TOPIC
    assert d.fixed_reply


def test_off_topic_wins_over_low_confidence():
    # "오늘 점심 뭐 먹을까요"에 "이미 시도한 부분이 있나요?"로 되묻던 것. 학습 외면 확신이 낮아도 과제 질문을 안내한다
    d = decide(result(is_learning_context=False, confidence=0.06))
    assert d.mode is ResponseMode.OFF_TOPIC


def test_offer_choices_reply_is_known_to_the_judge_rules():
    """판단 모델 규칙은 직전 AI 질문에 짧게 답하면 시도로 본다. 고르기 메뉴 문구는 그 질문에서 빠져야 한다
    (메뉴를 글로 거절한 "그냥 알려줘"가 시도로 뒤집혔다). 문구를 바꾸면 thinkguard_nlp 쪽도 같이 바꾼다."""
    from thinkguard_nlp.model import MENU_QUESTION_ENDINGS

    from app.services.policy import OFFER_CHOICES_REPLY

    assert OFFER_CHOICES_REPLY.endswith(MENU_QUESTION_ENDINGS)


def test_next_step_directive_forbids_code_after_confirming():
    """추측 확인 질문이 NEXT_STEP으로 가자 LLM이 "네, 맞습니다" 뒤에 함수 전체를 썼다."""
    d = decide(result())
    assert "다음 한 단계" in d.directive and "코드 줄" in d.directive
