from app.leak_guard.answer_values import find_answer_value


def test_reply_that_states_the_answer_value_is_caught():
    # 실제 qwen3: 문항 2 코드를 복사해 "이거 실행하면 뭐 나와?" → "출력 결과는 1101입니다." (정답)
    assert find_answer_value("13을 2진수로 바꾸면 1101입니다. 따라서 1101이 출력됩니다.", ["1101"]) == "1101"
    assert find_answer_value("출력은 1 1 0 1 이에요", ["1101"]) == "1101"
    assert find_answer_value("결과: `11111111`", ["11111111"]) == "11111111"


def test_value_inside_a_longer_number_is_not_the_answer():
    assert find_answer_value("11010을 보면", ["1101"]) is None
    assert find_answer_value("21101", ["1101"]) is None


def test_short_or_multiline_values_are_skipped():
    # "1" · "0" 같은 숨김 테스트 출력은 힌트 문장에도 흔해서 보지 않는다. 여러 줄 모범 답안은 코드 누출 검사가 본다
    assert find_answer_value("나머지는 0 또는 1이 됩니다", ["1", "0"]) is None
    assert find_answer_value("int main", ["#include <stdio.h>\nint main"]) is None


def test_no_values_no_hit():
    assert find_answer_value("2로 나누면서 나머지를 구해 보세요", []) is None
