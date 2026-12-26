"""Tests for Gemini and Ollama LLM provider adapters using mocks."""

from types import SimpleNamespace

import httpx
import pytest

from clanker_core.providers.base import (
    LLMEventType,
    LLMRequest,
    ProviderRateLimitError,
    TurnCancellationToken,
)
from clanker_core.providers.gemini import GeminiLLMProvider
from clanker_core.providers.ollama import OllamaLLMProvider
from clanker_core.providers.openrouter import OpenRouterLLMProvider


class _FakeGeminiStream:
    def __init__(self, texts: list[str]) -> None:
        self._iter = iter(texts)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return SimpleNamespace(text=next(self._iter))
        except StopIteration as exc:
            raise StopAsyncIteration from exc


class _FakeGeminiModels:
    def __init__(self, texts: list[str] | None = None, error: Exception | None = None) -> None:
        self._texts = texts or []
        self._error = error

    async def generate_content_stream(self, **_kwargs):
        if self._error is not None:
            raise self._error
        return _FakeGeminiStream(self._texts)


def _make_fake_gemini_client(texts: list[str] | None = None, error: Exception | None = None):
    return SimpleNamespace(aio=SimpleNamespace(models=_FakeGeminiModels(texts=texts, error=error)))


async def test_gemini_provider_streams_tokens() -> None:
    client = _make_fake_gemini_client(texts=["Oh, ", "brilliant."])
    provider = GeminiLLMProvider(api_key="dummy-key", client=client)
    req = LLMRequest(turn_id="t1", user_text="Hello")

    events = [e async for e in provider.generate(req)]
    assert [e.type for e in events] == [
        LLMEventType.TOKEN,
        LLMEventType.TOKEN,
        LLMEventType.COMPLETED,
    ]
    assert "".join(e.text_delta for e in events) == "Oh, brilliant."


async def test_gemini_provider_maps_rate_limit() -> None:
    client = _make_fake_gemini_client(error=RuntimeError("429 RESOURCE_EXHAUSTED"))
    provider = GeminiLLMProvider(api_key="dummy-key", client=client)
    req = LLMRequest(turn_id="t2", user_text="Hello")

    with pytest.raises(ProviderRateLimitError):
        _ = [e async for e in provider.generate(req)]


async def test_gemini_provider_respects_cancellation() -> None:
    client = _make_fake_gemini_client(texts=["one", "two", "three"])
    provider = GeminiLLMProvider(api_key="dummy-key", client=client)
    token = TurnCancellationToken()
    req = LLMRequest(turn_id="t3", user_text="Hello")

    collected = []
    async for event in provider.generate(req, cancel_token=token):
        collected.append(event.text_delta)
        token.cancel()

    assert collected == ["one"]


async def test_gemini_provider_yields_tool_call() -> None:
    fc = SimpleNamespace(name="play_music", args={"query": "blue"})
    chunk = SimpleNamespace(text="", function_calls=[fc])

    class _FakeToolStream:
        def __init__(self) -> None:
            self._done = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._done:
                raise StopAsyncIteration
            self._done = True
            return chunk

    class _ToolModels:
        async def generate_content_stream(self, **_kwargs):
            return _FakeToolStream()

    client = SimpleNamespace(aio=SimpleNamespace(models=_ToolModels()))
    provider = GeminiLLMProvider(api_key="dummy-key", client=client)
    req = LLMRequest(
        turn_id="t-fc",
        user_text="play blue",
        available_tools=[{"name": "play_music", "description": "Play", "parameters": {}}],
    )
    events = [e async for e in provider.generate(req)]
    assert events[0].type == LLMEventType.TOOL_CALL
    assert events[0].tool_name == "play_music"
    assert events[0].tool_arguments == {"query": "blue"}


async def test_ollama_provider_streams_ndjson() -> None:
    ndjson = (
        '{"message": {"role": "assistant", "content": "Beep "}, "done": false}\n'
        '{"message": {"role": "assistant", "content": "boop."}, "done": true}\n'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(200, content=ndjson.encode("utf-8"))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = OllamaLLMProvider(http_client=client)
        assert await provider.health_check() is True

        events = [e async for e in provider.generate(LLMRequest(turn_id="t4", user_text="Hi"))]
        assert [e.type for e in events] == [
            LLMEventType.TOKEN,
            LLMEventType.TOKEN,
            LLMEventType.COMPLETED,
        ]
        assert "".join(e.text_delta for e in events) == "Beep boop."


async def test_openrouter_provider_streams_sse() -> None:
    sse = (
        'data: {"choices": [{"delta": {"content": "Hello "}}]}\n\n'
        'data: {"choices": [{"delta": {"content": "world"}}]}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse.encode("utf-8"))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = OpenRouterLLMProvider(api_key="sk-or-test", http_client=client)
        assert await provider.health_check() is True
        events = [e async for e in provider.generate(LLMRequest(turn_id="t5", user_text="Hi"))]
        assert [e.type for e in events] == [
            LLMEventType.TOKEN,
            LLMEventType.TOKEN,
            LLMEventType.COMPLETED,
        ]
        assert "".join(e.text_delta for e in events) == "Hello world"


async def test_openrouter_provider_maps_rate_limit() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, content=b"rate limited")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = OpenRouterLLMProvider(api_key="sk-or-test", http_client=client)
        with pytest.raises(ProviderRateLimitError):
            _ = [e async for e in provider.generate(LLMRequest(turn_id="t6", user_text="Hi"))]


async def test_ollama_and_openrouter_emit_tool_calls() -> None:
    ollama_ndjson = (
        '{"message": {"role": "assistant", "tool_calls": [{"function": {"name": "get_current_time", "arguments": {"utc": true}}}]}, "done": true}\n'
    )
    transport_ol = httpx.MockTransport(lambda _r: httpx.Response(200, content=ollama_ndjson.encode()))
    async with httpx.AsyncClient(transport=transport_ol) as client:
        ol = OllamaLLMProvider(http_client=client)
        req = LLMRequest(turn_id="t-ol", user_text="time?", available_tools=[{"name": "get_current_time"}])
        evs = [e async for e in ol.generate(req)]
        assert evs[0].type == LLMEventType.TOOL_CALL
        assert evs[0].tool_name == "get_current_time"
        assert evs[0].tool_arguments == {"utc": True}

    or_sse = (
        'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "play_music", "arguments": "{\\"query\\": "}}]}}]}\n\n'
        'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\\"blue\\"}"}}]}}]}\n\n'
        "data: [DONE]\n\n"
    )
    transport_or = httpx.MockTransport(lambda _r: httpx.Response(200, content=or_sse.encode()))
    async with httpx.AsyncClient(transport=transport_or) as client:
        op = OpenRouterLLMProvider(api_key="sk-or-test", http_client=client)
        req = LLMRequest(turn_id="t-or", user_text="play blue", available_tools=[{"name": "play_music"}])
        evs = [e async for e in op.generate(req)]
        assert evs[0].type == LLMEventType.TOOL_CALL
        assert evs[0].tool_name == "play_music"
        assert evs[0].tool_arguments == {"query": "blue"}
