"""Integration tests for M2 personality + memory in ConversationOrchestrator."""

from collections.abc import AsyncIterator

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.config.settings import PrivacyMode, ProviderPreference
from clanker_core.memory.sqlite_repo import SQLiteMemoryRepository
from clanker_core.orchestrator.conversation import ConversationOrchestrator
from clanker_core.personality.models import MoodLabel
from clanker_core.providers.base import (
    LLMEvent,
    LLMEventType,
    LLMRequest,
    TurnCancellationToken,
)
from clanker_core.providers.router import AIRouter


class _CapturingProvider:
    name = "stub"
    is_cloud = False

    def __init__(self, reply_json: str) -> None:
        self._reply = reply_json
        self.last_request: LLMRequest | None = None

    async def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        self.last_request = request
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
        return True


async def test_orchestrator_updates_mood_and_persists_memory(tmp_path) -> None:
    repo = SQLiteMemoryRepository(tmp_path / "m2.db")
    stub = _CapturingProvider(
        '{"text": "Nice to meet you, Sam.", "emotion": "amused", "intensity": 0.6, "delivery": "witty", "expression": "smirk"}'
    )
    router = AIRouter(local_provider=stub, preference=ProviderPreference.OLLAMA)
    bus = EventBus()
    events_seen: list[str] = []

    async def on_event(ev: Event) -> None:
        events_seen.append(ev.name)

    bus.subscribe("*", on_event)

    orch = ConversationOrchestrator(
        router=router,
        event_bus=bus,
        privacy_mode=PrivacyMode.STRICT_LOCAL,
        memory_repo=repo,
        structured_output=True,
    )

    _ = [e async for e in orch.handle_user_message("My name is Sam and I like robots.")]
    assert orch.mood_manager.state.mood == MoodLabel.AMUSED
    assert "emotion.changed" in events_seen
    assert "memory.persisted" in events_seen
    assert len(repo.list_memories()) == 2

    # Second turn retrieves stored memory into prompt
    _ = [e async for e in orch.handle_user_message("Who am I, Sam?")]
    assert stub.last_request is not None
    assert any("Sam" in m for m in stub.last_request.retrieved_memories)
    repo.close()
