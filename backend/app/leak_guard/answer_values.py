"""정답 값 검사 — LLM 답변에 과제 정답 값(출력 예측 답 · 숨김 테스트 출력 · 확인 문제 답)이 그대로 있는가.

코드 누출 검사(thinkguard_nlp.leak)는 코드 모양만 본다. 학생이 문항 코드를 붙여 "이거 실행하면 뭐 나와?"라고
물으면 qwen3가 "출력 결과는 1101입니다"처럼 정답 값을 그대로 말했다. 값이 정해져 있으니 문자열로 확실하게 막는다.
"""

import re
from collections.abc import Iterable

MIN_VALUE_CHARS = 3
"""공백을 뺀 글자 수가 이보다 짧은 값("0", "1")은 힌트 문장에도 흔해서 보지 않는다"""


def _pattern(value: str) -> re.Pattern[str] | None:
    chars = [c for c in value if not c.isspace()]
    if "\n" in value.strip() or len(chars) < MIN_VALUE_CHARS:
        return None  # 여러 줄(모범 답안 코드)은 코드 누출 검사가 본다
    body = r"\s*".join(re.escape(c) for c in chars)  # "1 1 0 1"도 1101로 본다
    return re.compile(rf"(?<![0-9A-Za-z]){body}(?![0-9A-Za-z])")


def find_answer_value(reply: str, values: Iterable[str]) -> str | None:
    """답변에 들어 있는 첫 정답 값을 돌려준다. 없으면 None."""
    for value in values:
        pattern = _pattern(value)
        if pattern and pattern.search(reply):
            return value.strip()
    return None


_CONFIRM = re.compile(
    r"정답\s*(?:이에요|입니다|이네요|이야|이다|이죠|맞)|맞(?:아요|습니다|아|네요|어요|다|죠)(?![가-힣])"
    r"|잘\s*(?:구하|계산하|푸|하)셨|틀렸|틀려요|틀립니다|틀리네요|오답|correct|wrong",
    re.I,
)
"""학생이 쓴 값이 맞다 · 틀렸다고 판정하는 말. '맞는지 확인해 보세요'는 판정이 아니다."""


def check_answer_values(reply: str, values: Iterable[str], student_texts: Iterable[str]) -> str | None:
    """정답 값 검사 결과 사유. 막지 않으면 None.

    - 학생 턴(이번 메시지 포함)에 이미 나온 값은 학생이 직접 구한 값이라 말해도 된다. AI 턴은 근거가 아니다.
      학생 값을 받아 말하는 LLM 답이 매번 막혀 힌트가 멈췄다 ("13 2진수로 변환하면 1101 까지 했어").
    - 대신 그 값이 맞다 · 틀렸다고 판정하면 막는다. 찍어서 물으면 정답 판정 도구가 된다.
    """
    values = list(values)
    student = "\n".join(student_texts)
    said = {v for v in values if find_answer_value(student, [v])}
    if find_answer_value(reply, [v for v in values if v not in said]):
        return "answer_value"
    if said and find_answer_value(reply, said) and _CONFIRM.search(reply):
        return "answer_confirm"
    return None
