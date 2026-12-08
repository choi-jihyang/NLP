from abc import ABC, abstractmethod

from app.schemas.chat import ChatTurn


class LLMProvider(ABC):
    """LLM 호출 추상화. 모델을 바꿀 때는 이 인터페이스의 구현만 추가한다."""

    name: str

    @abstractmethod
    async def generate(self, system_prompt: str, messages: list[ChatTurn]) -> str:
        """시스템 프롬프트와 대화(오래된 순, 마지막이 학생의 새 메시지)를 받아 답변 텍스트를 돌려준다."""

    async def warm_up(self) -> None:  # noqa: B027 — 미리 불러올 것이 없는 Provider는 아무것도 하지 않는다
        """서버가 켜질 때 모델을 미리 준비한다. 기본은 아무것도 하지 않는다."""

    async def prefill(self, system_prompt: str, messages: list[ChatTurn]) -> None:  # noqa: B027
        """곧 보낼 요청의 프롬프트를 미리 읽혀 둔다(답은 쓰지 않는다). 기본은 아무것도 하지 않는다."""
