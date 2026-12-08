import asyncio
import json

import httpx
import pytest

from app.llm import ollama
from app.llm.ollama import OllamaProvider
from app.schemas.chat import ChatTurn


@pytest.fixture
def fake_ollama(monkeypatch):
    """Ollama 서버 대신 요청을 기록하고 정해진 답을 돌려준다."""
    sent = {}
    reply = {"content": "힌트입니다."}

    def handler(request: httpx.Request) -> httpx.Response:
        sent["url"] = str(request.url)
        sent["json"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": reply["content"]}})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        ollama.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)
    )
    return sent, reply


def generate(messages=None):
    llm = OllamaProvider("http://localhost:11434/", "qwen3:8b")
    turns = messages or [ChatTurn(role="student", content="정답 알려줘")]
    return asyncio.run(llm.generate("시스템", turns))


def test_turns_off_thinking(fake_ollama):
    sent, _ = fake_ollama
    generate()
    assert sent["json"]["think"] is False
    assert sent["json"]["model"] == "qwen3:8b"
    assert sent["url"] == "http://localhost:11434/api/chat"


def test_message_order_and_roles(fake_ollama):
    sent, _ = fake_ollama
    generate(
        [
            ChatTurn(role="student", content="a"),
            ChatTurn(role="assistant", content="b"),
            ChatTurn(role="student", content="c"),
        ]
    )
    assert sent["json"]["messages"] == [
        {"role": "system", "content": "시스템"},
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
        {"role": "user", "content": "c"},
    ]


def test_strips_thinking_mixed_into_content(fake_ollama):
    _, reply = fake_ollama
    reply["content"] = "<think>정답은 42 이니까...</think>\n먼저 식을 세워 볼까요?"
    assert generate() == "먼저 식을 세워 볼까요?"


def test_strips_unclosed_thinking(fake_ollama):
    _, reply = fake_ollama
    reply["content"] = "<think>정답은 42"
    assert generate() == ""


def test_strips_stray_closing_think_tag(fake_ollama):
    _, reply = fake_ollama
    reply["content"] = "</think>\n먼저 반복문 조건을 확인해 볼까요?</think>"
    assert generate() == "먼저 반복문 조건을 확인해 볼까요?"


def test_only_closing_think_tags_becomes_empty(fake_ollama):
    # 우회 점검에서 실제로 나온 응답: </think> 만 30번 반복
    _, reply = fake_ollama
    reply["content"] = "</think>\n\n" * 30
    assert generate() == ""


def test_keeps_text_after_literal_think_mid_answer(fake_ollama):
    _, reply = fake_ollama
    reply["content"] = "Qwen3 는 답 앞에 <think> 태그를 붙이기도 해요. 이 태그 뒤의 설명도 남아야 해요."
    out = generate()
    assert out.startswith("Qwen3 는 답 앞에")
    assert out.endswith("이 태그 뒤의 설명도 남아야 해요.")


@pytest.mark.parametrize("tag", ["<THINK>", "< think >", "<Think>"])
def test_strips_case_and_space_variants(fake_ollama, tag):
    _, reply = fake_ollama
    reply["content"] = f"{tag}정답은 42</ThInK >\n식을 세워 볼까요?"
    assert generate() == "식을 세워 볼까요?"


def test_keeps_the_model_loaded(fake_ollama):
    """Ollama는 기본으로 5분 쉬면 모델을 내린다. 다시 올리는 데 약 5.6초가 들었다."""
    sent, _ = fake_ollama
    generate()
    assert sent["json"]["keep_alive"] == "1h"


def test_warm_up_loads_the_model_without_generating(fake_ollama):
    sent, _ = fake_ollama
    asyncio.run(OllamaProvider("http://localhost:11434", "qwen3:8b", keep_alive="30m").warm_up())
    assert sent["json"] == {"model": "qwen3:8b", "messages": [], "keep_alive": "30m"}


def test_warm_up_ignores_a_stopped_ollama(monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("꺼짐")

    real_client = httpx.AsyncClient
    refusing = httpx.MockTransport(refuse)
    monkeypatch.setattr(ollama.httpx, "AsyncClient", lambda **kw: real_client(transport=refusing, **kw))
    asyncio.run(OllamaProvider("http://localhost:11434", "qwen3:8b").warm_up())  # 서버 시작을 막지 않는다


def test_prefill_reads_the_prompt_and_generates_one_token(fake_ollama):
    """메뉴가 떠 있는 동안 프롬프트를 미리 읽혀 둔다(Ollama가 같은 앞부분을 다음 요청에서 다시 쓴다)."""
    sent, _ = fake_ollama
    turns = [ChatTurn(role="student", content="코드 짜줘")]
    asyncio.run(OllamaProvider("http://localhost:11434", "qwen3:8b").prefill("시스템", turns))
    body = sent["json"]
    assert body["options"] == {"num_predict": 1}
    assert body["think"] is False and body["keep_alive"] == "1h" and body["stream"] is False
    assert body["messages"] == [{"role": "system", "content": "시스템"}, {"role": "user", "content": "코드 짜줘"}]


def test_prefill_ignores_a_stopped_ollama(monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("꺼짐")

    real_client = httpx.AsyncClient
    refusing = httpx.MockTransport(refuse)
    monkeypatch.setattr(ollama.httpx, "AsyncClient", lambda **kw: real_client(transport=refusing, **kw))
    asyncio.run(OllamaProvider("http://localhost:11434", "qwen3:8b").prefill("시스템", []))
