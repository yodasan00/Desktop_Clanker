"""Tests for AIRouter, CircuitBreaker, and ConversationOrchestrator."""

from collections.abc import AsyncIterator

import pytest

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.config.settings import PrivacyMode, ProviderPreference
from clanker_core.orchestrator.conversation import ConversationOrchestrator
from clanker_core.providers.base import (
    LLMEvent,
    LLMEventType,
    LLMRequest,
    ProviderError,
    ProviderTimeoutError,
    TurnCancellationToken,
)
from clanker_core.providers.router import AIRouter, CircuitBreaker


class _StubProvider:
    def __init__(
        self,
        name: str,
        is_cloud: bool,
        reply: str = "ok",
        fail_with: Exception | None = None,
    ) -> None:
        self.name = name
        self.is_cloud = is_cloud
        self._reply = reply
        self._fail_with = fail_with
        self.calls = 0

    async def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        self.calls += 1
        if self._fail_with is not None:
            raise self._fail_with
        if cancel_token and cancel_token.is_cancelled:
            return
        yield LLMEvent(
            type=LLMEventType.TOKEN,
            turn_id=request.turn_id,
            text_delta=self._reply,
            provider_name=self.name,
        )
        yield LLMEvent(
            type=LLMEventType.COMPLETED,
            turn_id=request.turn_id,
            provider_name=self.name,
        )

    async def health_check(self) -> bool:
        return self._fail_with is None


async def test_router_strict_local_blocks_cloud() -> None:
    cloud = _StubProvider("gemini", is_cloud=True, reply="from-cloud")
    local = _StubProvider("ollama", is_cloud=False, reply="from-local")
    router = AIRouter(cloud_provider=cloud, local_provider=local)

    req = LLMRequest(user_text="hi", privacy_mode=PrivacyMode.STRICT_LOCAL)
    events = [e async for e in router.generate(req)]

    assert cloud.calls == 0
    assert local.calls == 1
    assert events[0].text_delta == "from-local"


async def test_router_bounded_fallback_on_cloud_timeout() -> None:
    cloud = _StubProvider(
        "gemini",
        is_cloud=True,
        fail_with=ProviderTimeoutError("timed out"),
    )
    local = _StubProvider("ollama", is_cloud=False, reply="fallback-reply")
    router = AIRouter(
        cloud_provider=cloud,
        local_provider=local,
        preference=ProviderPreference.AUTO,
    )

    req = LLMRequest(user_text="hi", privacy_mode=PrivacyMode.CLOUD_FILTERED)
    events = [e async for e in router.generate(req)]

    assert cloud.calls == 1
    assert local.calls == 1
    assert events[0].text_delta == "fallback-reply"


def test_circuit_breaker_opens_and_recovers() -> None:
    now = 100.0

    def clock() -> float:
        return now

    cb = CircuitBreaker(threshold=2, cooldown_s=30.0, clock=clock)
    assert cb.is_open() is False
    cb.record_failure()
    assert cb.is_open() is False
    cb.record_failure()
    assert cb.is_open() is True

    now += 31.0
    assert cb.is_open() is False


async def test_router_raises_when_all_providers_fail() -> None:
    cloud = _StubProvider("gemini", is_cloud=True, fail_with=ProviderError("down"))
    local = _StubProvider("ollama", is_cloud=False, fail_with=ProviderError("down"))
    router = AIRouter(cloud_provider=cloud, local_provider=local)

    with pytest.raises(ProviderError):
        _ = [e async for e in router.generate(LLMRequest(user_text="hi"))]


async def test_orchestrator_bounded_history_and_events() -> None:
    local = _StubProvider("ollama", is_cloud=False, reply="Sarcastic reply.")
    router = AIRouter(local_provider=local, preference=ProviderPreference.OLLAMA)
    bus = EventBus()
    seen_events: list[str] = []

    async def capture(event: Event) -> None:
        seen_events.append(event.name)

    bus.subscribe("*", capture)
    orch = ConversationOrchestrator(
        router=router,
        event_bus=bus,
        privacy_mode=PrivacyMode.STRICT_LOCAL,
        max_history_turns=2,
    )

    for i in range(3):
        _ = [e async for e in orch.handle_user_message(f"msg {i}")]

    # 2 turns max = 4 messages
    assert len(orch.history) == 4
    assert orch.history[0].content == "msg 1"
    assert "conversation.turn_started" in seen_events
    assert "llm.response_completed" in seen_events


async def test_router_cloud_fallback_chain_and_openrouter_preference() -> None:
    gemini = _StubProvider("gemini", is_cloud=True, fail_with=ProviderTimeoutError("t/o"))
    gemini_fb = _StubProvider("gemini_fallback", is_cloud=True, reply="from-3.1-lite")
    openrouter = _StubProvider("openrouter", is_cloud=True, reply="from-openrouter")
    local = _StubProvider("ollama", is_cloud=False, reply="from-local")

    router = AIRouter(
        cloud_providers=[gemini, gemini_fb, openrouter],
        local_provider=local,
        preference=ProviderPreference.AUTO,
    )

    events = [e async for e in router.generate(LLMRequest(user_text="hi"))]
    assert gemini.calls == 1
    assert gemini_fb.calls == 1
    assert openrouter.calls == 0
    assert events[0].text_delta == "from-3.1-lite"

    router.preference = ProviderPreference.OPENROUTER
    events2 = [e async for e in router.generate(LLMRequest(user_text="hi"))]
    assert openrouter.calls == 1
    assert events2[0].text_delta == "from-openrouter"


def test_build_orchestrator_wires_gemini_fallback_and_openrouter() -> None:
    from clanker_core.cli import build_orchestrator
    from clanker_core.config.settings import ClankerSettings

    settings = ClankerSettings(
        _env_file=None,
        gemini_api_key="AIzaDummyKeyForTest1234567890",
        openrouter_api_key="sk-or-dummy-test-key",
    )
    _orch, router = build_orchestrator(settings)
    names = [p.name for p in router._cloud_providers]
    assert names == ["gemini", "gemini_fallback", "openrouter"]
