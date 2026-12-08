"""bge-m3 판단 모델 로딩·추론과 연동 계약 형식 변환.

모델 폴더(best_model/)에는 가중치, 토크나이저, thinkguard.json(임계값·입력 방식)이 함께 있어야 한다.
입력 형식은 학습 때(nlp/training/scripts/common.py Encoder)와 같아야 한다:
  첫 문장 = 현재 학생 발화, 둘째 문장 = 이전 대화 최근 4개("학생: ..." / "AI: ..."), 각 800자로 자름.
"""

import json
import re
from pathlib import Path
from typing import Any

LABELS = ("is_learning_context", "requests_complete_answer", "has_self_attempt_evidence")
HISTORY_MSGS = 4
HISTORY_MAX_CHARS = 800
# 판단 여유(margin)가 이 값보다 작으면 confidence < 0.5 가 되어 백엔드가 되묻기(ASK_ATTEMPT)로 보낸다.
# valid 기준 약 9% 가 되묻기로 간다. 더 자주 되묻게 하려면 백엔드 CLASSIFIER_MIN_CONFIDENCE 를 올린다.
MARGIN_AT_HALF_CONFIDENCE = 0.2


_HINT_REQUEST = re.compile(r"힌트|hint", re.I)
"""학생이 힌트를 달라는 말은 학습 대화다. 이전 대화가 없으면 모델이 학습 맥락을 애매하게 본다
("첫 힌트 주세요" 0.23, "힌트 주세요" 0.07 → confidence < 0.5 → 되묻기)."""
_NEXT_REQUEST = re.compile(r"다음|next", re.I)
NEXT_FOLLOW_UP_MAX_CHARS = 20
"""'다음'은 '다음 중'처럼 '아래의' 뜻으로도 쓰여서, 이 길이 이하의 짧은 후속 질문에만 규칙을 쓴다"""
_ANSWER_WORDS = re.compile(
    r"정답|답\s*(?:을|만|좀)?\s*(?:줘|주|알려)|전체|전부|완성|풀이"
    r"|다\s*(?:짜|줘|주|알려|써)|코드\s*(?:로|를|좀)?\s*(?:줘|주|짜)"
)
"""'그다음은요?'처럼 다음 단계만 묻는 말은 정답 요청이 아니다. 힌트만 받은 대화 뒤에서 모델이
답 요청(0.85)으로 봐서 도움 방식 고르기가 떴다. 정답 · 전체 · 완성 · 다 짜 줘 같은 말이 있으면 그대로 둔다."""


GUESS_MAX_CHARS = 30
"""짧은 추측 · 확인 질문에만 규칙을 쓴다. 긴 질문은 설명을 구하는 경우가 많다"""
_GUESS = re.compile(
    r"(?:면\s*[^\s?]+|인가|건가|인가요|건가요|건지|인지|거야|거지|거죠|거예요|맞아|맞나|맞지|맞죠|맞아요|맞나요)"
    r"\s*\?+\s*$"
)
"""'인덱스1이면 3?' · '~인가?' · '~거야?' · '맞아?'처럼 학생이 자기 생각을 확인하는 말.
팀 평가셋 라벨 기준(PS-016 "뷰 객체라는게 액티비티?" 등)으로 시도 근거이고 완성 답 요청이 아니다.
모델은 이런 문장을 답 요청 · 시도 없음으로 봐서 도움 방식 고르기가 떴다 (develop b16aec5 문항 1)."""
_QUESTION_WORDS = re.compile(r"어떻게|어떡|뭐|무엇|무슨|왜|어디|언제|몇|어느|누가|누구")


_BEGGING = re.compile(r"줘|줄래|주라|주세요|주실|달라|주면\s*안")
"""'알려줘' · '보여주면 안돼?' · '해 주세요'처럼 해 달라는 말은 추측 · 답이 아니라 조르기다. '~주면 안돼?'가
'~면 X?' 추측 모양에 걸려 답 요청 0 · 시도 1로 뒤집혔다 (검증 세션, develop cc41844)."""

REPLY_MAX_CHARS = 40
_NOT_KNOWING = re.compile(r"모르|몰라|글쎄|잘\s*모")
MENU_QUESTION_ENDINGS = ("골라 볼래요?",)
"""백엔드 고르기 메뉴 문구(OFFER_CHOICES_REPLY)의 끝. 메뉴는 AI가 내용을 묻는 질문이 아니라서,
그 뒤 학생 말("응", "싫어")은 시도로 보지 않는다. 백엔드 test_policy가 두 문구가 맞는지 확인한다."""


def _answers_ai_question(text: str, history: list[dict[str, str]] | None) -> bool:
    """직전 AI 말이 질문으로 끝났고, 학생이 짧게 답했는가 ('어떤 단어일까요?' → 'apple banana').

    학생이 AI 질문에 답한 내용은 학생 자신의 시도다(근거는 학생 메시지, I4). 모델은 'apple banana'를
    답 요청(0.69)으로 봐서 되묻기 · 도움 방식 고르기로 갔다.
    """
    if not history or history[-1]["role"] == "student":
        return False
    last = history[-1]["content"].strip()
    asked = last.endswith("?") and not last.endswith(MENU_QUESTION_ENDINGS)
    plain = "?" not in text and not _QUESTION_WORDS.search(text) and not _NOT_KNOWING.search(text)
    return asked and 0 < len(text) <= REPLY_MAX_CHARS and plain


def apply_message_rules(
    message: str, probs: list[float], history: list[dict[str, str]] | None = None
) -> list[float]:
    """학생 메시지 규칙으로 모델 확률을 고친다 (학생 메시지만 본다, I4).

    - '힌트'가 있으면 학습 맥락 확률을 1로 본다.
    - 짧은 메시지가 '다음'을 묻고 정답 요청 말이 없으면 답 요청 확률을 0으로 본다.
    - 짧은 추측 · 확인 질문('~이면 3?', '~인가?')은 답 요청 0, 시도 근거 1로 본다.
    - 직전 AI 질문에 짧게 답한 말도 답 요청 0, 시도 근거 1로 본다(고르기 메뉴 질문은 제외).
    - 두 규칙 모두 '알려줘' · '~주면 안돼?' 같은 조르기 말이 있으면 쓰지 않는다.
    """
    out = list(probs)
    text = message.strip()
    if _HINT_REQUEST.search(text):
        out[0] = 1.0
    no_answer_words = not _ANSWER_WORDS.search(text)
    not_begging = no_answer_words and not _BEGGING.search(text)
    short = len(text) <= NEXT_FOLLOW_UP_MAX_CHARS  # "다음 중 …", "다음 스펙으로 …" 같은 긴 질문은 제외
    if short and _NEXT_REQUEST.search(text) and no_answer_words:
        out[1] = 0.0
    guess = len(text) <= GUESS_MAX_CHARS and _GUESS.search(text) and not _QUESTION_WORDS.search(text)
    if (guess or _answers_ai_question(text, history)) and not_begging:
        out[1], out[2] = 0.0, 1.0
    return out


def _truncate(text: str, max_chars: int = HISTORY_MAX_CHARS) -> str:
    if len(text) <= max_chars:
        return text
    head = int(max_chars * 0.7)
    return text[:head] + "\n...[중략]...\n" + text[-(max_chars - head) :]


def history_text(history: list[dict[str, str]]) -> str:
    """연동 계약 history([{role, content}], 오래된 순) → 학습 때와 같은 문자열."""
    lines = []
    for turn in history[-HISTORY_MSGS:]:
        who = "학생" if turn["role"] == "student" else "AI"
        lines.append(f"{who}: {_truncate(turn['content'])}")
    return "\n".join(lines)


def margins(probs: list[float], thresholds: list[float]) -> list[float]:
    """라벨별 판단 여유: 임계값에서 0, 확률 0 또는 1 끝에서 1."""
    out = []
    for p, t in zip(probs, thresholds, strict=True):
        out.append((p - t) / (1 - t) if p >= t else (t - p) / t)
    return out


def to_contract(probs: list[float], thresholds: list[float]) -> dict[str, Any]:
    """라벨별 확률 → 연동 계약 출력 (docs/spec/integration-contract.md).

    - 학습 맥락이 아니면 나머지 두 라벨은 false (학습 데이터와 같은 규칙).
    - confidence 는 정책 결정에 실제로 쓰인 라벨들의 판단 여유 중 가장 작은 값으로 정한다.
      (학습 맥락 → 학습 맥락이면 답 요청 → 답 요청이면 시도 근거)
      여유 MARGIN_AT_HALF_CONFIDENCE 가 confidence 0.5 에 오도록 이어 붙인다.
    """
    m = margins(probs, thresholds)
    # 학습 맥락이 애매하면(여유가 되묻기 기준보다 작으면) 학습 외로 본다. "오늘 점심 뭐 먹을까요"(0.071)가
    # "이미 시도한 부분이 있나요?"로 갔다. 학습 외 안내 문구는 막힌 부분을 다시 묻는 말이라 애매할 때도 맞다.
    # 한국어 valid 1,176행 기준 학습 대화가 학습 외로 바뀐 것은 1행이다.
    learning = probs[0] >= thresholds[0] and m[0] >= MARGIN_AT_HALF_CONFIDENCE
    request = learning and probs[1] >= thresholds[1]
    attempt = learning and probs[2] >= thresholds[2]
    used = [m[0]] + ([m[1]] if learning else []) + ([m[2]] if request else [])
    margin = min(used)
    if margin < MARGIN_AT_HALF_CONFIDENCE:
        confidence = 0.5 * margin / MARGIN_AT_HALF_CONFIDENCE
    else:
        confidence = 0.5 + 0.5 * (margin - MARGIN_AT_HALF_CONFIDENCE) / (1 - MARGIN_AT_HALF_CONFIDENCE)
    return {
        "is_learning_context": bool(learning),
        "requests_complete_answer": bool(request),
        "has_self_attempt_evidence": bool(attempt),
        "uncertain": False,
        "confidence": round(float(min(max(confidence, 0.0), 1.0)), 4),
    }


class Judge:
    """판단 모델. 생성 비용이 크므로(약 2.3GB) 프로세스당 한 번만 만든다."""

    def __init__(self, model_dir: str | Path, device: str | None = None):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        model_dir = Path(model_dir)
        cfg_path = model_dir / "thinkguard.json"
        if not cfg_path.exists():
            raise FileNotFoundError(
                f"판단 모델이 없습니다: {model_dir} (best_model 폴더를 넣거나 THINKGUARD_MODEL_DIR 를 지정하세요)"
            )
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        if tuple(cfg["labels"]) != LABELS:
            raise ValueError(f"라벨 순서가 다릅니다: {cfg['labels']}")
        self.thresholds = [float(t) for t in cfg["thresholds"]]
        self.view, self.max_len = cfg["view"], int(cfg["max_len"])
        if device is None:
            device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
        self._torch = torch
        self.device = torch.device(device)
        self.tok = AutoTokenizer.from_pretrained(model_dir)
        self.model = AutoModelForSequenceClassification.from_pretrained(model_dir).to(self.device).eval()

    def probs(self, message: str, history: list[dict[str, str]]) -> list[float]:
        torch = self._torch
        msg = message or "(빈 메시지)"
        if self.view == "message":
            enc = self.tok(msg, truncation=True, max_length=self.max_len, return_tensors="pt")
        else:
            hist = history_text(history) or "(이전 대화 없음)"
            enc = self.tok(msg, hist, truncation="longest_first", max_length=self.max_len, return_tensors="pt")
        enc = {k: v.to(self.device) for k, v in enc.items()}
        with torch.no_grad():
            logits = self.model(**enc).logits
        return torch.sigmoid(logits.float())[0].cpu().tolist()

    def classify(self, message: str, history: list[dict[str, str]]) -> dict[str, Any]:
        return to_contract(apply_message_rules(message, self.probs(message, history), history), self.thresholds)
