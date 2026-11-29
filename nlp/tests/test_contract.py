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
