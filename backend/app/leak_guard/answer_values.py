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
