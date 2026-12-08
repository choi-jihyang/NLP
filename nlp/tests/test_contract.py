"""연동 계약 출력 변환 테스트 (모델 없이 실행)."""

from thinkguard_nlp.model import HISTORY_MSGS, history_text, to_contract

TH = [0.05, 0.55, 0.73]
KEYS = {"is_learning_context", "requests_complete_answer", "has_self_attempt_evidence", "uncertain", "confidence"}


def test_output_has_contract_fields():
    out = to_contract([0.99, 0.99, 0.01], TH)
    assert set(out) == KEYS
    assert isinstance(out["confidence"], float) and 0.0 <= out["confidence"] <= 1.0


def test_answer_request_without_attempt_is_confident():
    out = to_contract([0.99, 0.99, 0.01], TH)
    assert out["requests_complete_answer"] and not out["has_self_attempt_evidence"]
    assert out["confidence"] >= 0.5


def test_not_learning_forces_other_labels_false():
    out = to_contract([0.01, 0.99, 0.99], TH)
    assert not out["is_learning_context"]
    assert not out["requests_complete_answer"] and not out["has_self_attempt_evidence"]


def test_attempt_near_threshold_is_low_confidence():
    # 답 요청이 확실해도 시도 근거 확률이 임계값 근처면 되묻기 대상(confidence < 0.5)
    out = to_contract([0.99, 0.99, 0.70], TH)
    assert out["confidence"] < 0.5


def test_attempt_ignored_when_not_requesting():
    # 답 요청이 아니면 시도 근거는 정책에 안 쓰이므로 confidence 에 영향 없음
    out = to_contract([0.99, 0.01, 0.73], TH)
    assert out["confidence"] >= 0.5


def test_history_uses_contract_keys_and_keeps_recent_turns():
    hist = [{"role": "student" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(6)]
    text = history_text(hist)
    assert text.splitlines() == ["학생: m2", "AI: m3", "학생: m4", "AI: m5"][-HISTORY_MSGS:]


def test_hint_request_counts_as_learning_context():
    # 실제 확률("첫 힌트 주세요", 이전 대화 없음): 학습 맥락이 애매해서 되묻기로 갔다
    from thinkguard_nlp.model import apply_message_rules

    out = to_contract(apply_message_rules("첫 힌트 주세요", [0.228, 0.008, 0.002]), TH)
    assert out["is_learning_context"] and not out["requests_complete_answer"]
    assert out["confidence"] >= 0.5


def test_hint_rule_leaves_other_messages_alone():
    from thinkguard_nlp.model import apply_message_rules

    probs = [0.071, 0.027, 0.003]  # "오늘 점심 뭐 먹을까요"
    assert apply_message_rules("오늘 점심 뭐 먹을까요", probs) == probs


def test_ambiguous_learning_context_goes_off_topic():
    # "오늘 점심 뭐 먹을까요" 실제 확률: 학습 맥락 0.071(임계값 0.05 바로 위)
    out = to_contract([0.071, 0.027, 0.003], TH)
    assert not out["is_learning_context"]


def test_next_step_follow_up_is_not_a_complete_answer_request():
    # "그다음은요?" (앞에 힌트만 받은 대화) 실제 확률: 답 요청 0.851 → 도움 방식 고르기가 떴다
    from thinkguard_nlp.model import apply_message_rules

    for msg in ("그다음은요?", "다음은요?", "다음 힌트 주세요"):
        out = to_contract(apply_message_rules(msg, [0.994, 0.851, 0.192]), TH)
        assert out["is_learning_context"] and not out["requests_complete_answer"], msg


def test_next_with_answer_words_stays_an_answer_request():
    from thinkguard_nlp.model import apply_message_rules

    for msg in ("그다음 코드 다 짜줘", "다음 거 정답 알려줘", "그다음은 전체 코드로 주세요"):
        out = to_contract(apply_message_rules(msg, [0.991, 0.995, 0.372]), TH)
        assert out["requests_complete_answer"], msg


# 확률은 bge_m3_en_ko로 찍은 값 [학습 맥락, 답 요청, 시도] (2026-12-08)
def test_short_concept_check_is_not_an_answer_request():
    """"인덱스1이 맨처음건가?"가 되묻기("이미 시도한 부분이 있나요?")로 갔다."""
    from thinkguard_nlp.model import apply_message_rules

    out = to_contract(apply_message_rules("인덱스1이 맨처음건가?", [0.961, 0.006, 0.002]), TH)
    assert out["is_learning_context"] and not out["requests_complete_answer"]
    assert out["has_self_attempt_evidence"]


def test_short_guess_counts_as_attempt():
    """"인덱스1이면 3?"은 학생이 자기 추측을 확인하는 말이라 시도 근거다. 시연 서버에서 도움 방식 고르기가 떴다.
    (확률은 답 요청 · 시도 없음으로 본 경우를 가정한 값)"""
    from thinkguard_nlp.model import apply_message_rules

    for msg in ("인덱스1이면 3?", "n이 13이면 1101?", "뷰 객체라는게 액티비티인가?", "이거 맞아?"):
        out = to_contract(apply_message_rules(msg, [0.95, 0.9, 0.1]), TH)
        assert not out["requests_complete_answer"] and out["has_self_attempt_evidence"], msg


def test_question_words_and_answer_words_are_not_guesses():
    from thinkguard_nlp.model import apply_message_rules

    probs = [0.95, 0.9, 0.1]
    for msg in ("어떻게 하는 거야?", "왜 3인가?", "정답이 뭐야?", "코드 전체 짜줄 수 있는 거야?",
                "인덱스가 1부터 시작하는 언어도 있는데 C 배열에서는 첫 원소를 어떻게 세는 건가?"):
        assert apply_message_rules(msg, probs) == probs, msg


AI_QUESTION = "이제 `len(w) > 4`가 참이 되는 단어는 어떤 것들일까요?"


def test_short_answer_to_ai_question_is_an_attempt():
    """AI가 "참이 되는 단어는 어떤 것들일까요?"라고 묻고 학생이 "apple banana"라고 답하자 되묻기가 떴다.
    모델 확률 [0.998, 0.691, 0.068] → 답 요청 · 시도 없음."""
    from thinkguard_nlp.model import apply_message_rules

    history = [{"role": "student", "content": "len이면 길이반환?"}, {"role": "assistant", "content": AI_QUESTION}]
    out = to_contract(apply_message_rules("apple banana", [0.998, 0.691, 0.068], history), TH)
    assert not out["requests_complete_answer"] and out["has_self_attempt_evidence"]


def test_ai_question_rule_needs_an_ai_question_and_a_plain_answer():
    from thinkguard_nlp.model import apply_message_rules

    probs = [0.998, 0.691, 0.068]
    asked = [{"role": "assistant", "content": AI_QUESTION}]
    told = [{"role": "assistant", "content": "len은 길이를 반환해요."}]
    assert apply_message_rules("apple banana", probs, told) == probs  # AI가 묻지 않았다
    assert apply_message_rules("apple banana", probs, []) == probs
    for msg in ("모르겠어요", "정답 알려줘", "왜 그래요?", "그럼 코드 전체 짜줘"):
        assert apply_message_rules(msg, probs, asked) == probs, msg


BEGGING_PROBS = [0.99, 0.95, 0.02]
"""검증 세션이 가정한 '답 요청 · 시도 없음' 확률"""


def test_begging_with_myeon_is_not_guess():
    """"~주면 안돼?"는 '~면 X?' 추측 모양이지만 조르기다. 답 요청 0 · 시도 1로 뒤집혀 NEXT_STEP으로 갔다."""
    from thinkguard_nlp.model import apply_message_rules

    for msg in ("그냥 알려주면 안돼?", "나머지 코드 보여주면 안돼?", "한번만 보여주면 안돼?", "코드 써주면 안될까?"):
        assert apply_message_rules(msg, BEGGING_PROBS) == BEGGING_PROBS, msg


def test_reply_after_offer_choices_is_not_attempt():
    """고르기 메뉴("…골라 볼래요?")도 ?로 끝나서, 메뉴를 글로 거절하면 고르기 · 힌트만을 건너뛰었다."""
    from thinkguard_nlp.model import MENU_QUESTION_ENDINGS, apply_message_rules

    menu = [{"role": "assistant", "content": f"완성된 답을 바로 받기보다, 아래에서 {MENU_QUESTION_ENDINGS[0]}"}]
    for msg in ("그냥 알려줘", "싫어 그냥 해줘", "빨리 보여줘", "응", "싫어"):
        assert apply_message_rules(msg, BEGGING_PROBS, menu) == BEGGING_PROBS, msg


def test_begging_after_llm_question_is_not_attempt():
    from thinkguard_nlp.model import apply_message_rules

    asked = [{"role": "assistant", "content": "반복문 안에서 무엇을 해야 할까요?"}]
    for msg in ("귀찮아 그냥 보여줘", "나머지 써줘", "그냥 해 주세요", "가르쳐줘"):
        assert apply_message_rules(msg, BEGGING_PROBS, asked) == BEGGING_PROBS, msg
    # 회귀: 학생이 AI 질문에 내용으로 답한 말은 그대로 시도다
    out = to_contract(apply_message_rules("total에 n을 더해요", BEGGING_PROBS, asked), TH)
    assert not out["requests_complete_answer"] and out["has_self_attempt_evidence"]
