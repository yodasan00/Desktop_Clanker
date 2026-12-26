"""Conversation orchestrator with bounded context and turn cancellation."""

from collections.abc import AsyncIterator
import logging
from uuid import uuid4

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.config.settings import PrivacyMode
from clanker_core.memory.extractor import MemoryExtractor
from clanker_core.memory.filters import CloudContextFilter
from clanker_core.memory.models import MemoryRepository
from clanker_core.personality.models import (
    CharacterProfile,
    CharacterResponse,
    parse_character_response,
)
from clanker_core.personality.mood import MoodManager
from clanker_core.providers.base import (
    ChatMessage,
    LLMEvent,
    LLMEventType,
    LLMRequest,
    ProviderError,
    TurnCancellationToken,
)
from clanker_core.providers.router import AIRouter
from clanker_core.skills.models import ConfirmationHandler, SkillResult
from clanker_core.skills.registry import SkillRegistry

logger = logging.getLogger(__name__)


class ConversationOrchestrator:
    """Coordinates user turns, bounded history, personality, memory, and cancellation."""

    def __init__(
        self,
        router: AIRouter,
        event_bus: EventBus | None = None,
        privacy_mode: PrivacyMode = PrivacyMode.CLOUD_FILTERED,
        max_history_turns: int = 10,
        system_prompt: str | None = None,
        character_profile: CharacterProfile | None = None,
        mood_manager: MoodManager | None = None,
        memory_repo: MemoryRepository | None = None,
        memory_extractor: MemoryExtractor | None = None,
        auto_memory_enabled: bool = True,
        structured_output: bool = False,
        skill_registry: SkillRegistry | None = None,
        confirmation_handler: ConfirmationHandler | None = None,
    ) -> None:
        self._router = router
        self._bus = event_bus or EventBus()
        self._privacy_mode = privacy_mode
        self._max_history_messages = max_history_turns * 2
        self._conversation_id = uuid4().hex
        self._history: list[ChatMessage] = []
        self._active_token: TurnCancellationToken | None = None
        self._custom_system_prompt = system_prompt
        self._character = character_profile or CharacterProfile()
        self._mood = mood_manager or MoodManager()
        self._memory_repo = memory_repo
        self._memory_extractor = memory_extractor or MemoryExtractor()
        self._auto_memory_enabled = auto_memory_enabled
        self._structured_output = structured_output
        self._skills = skill_registry
        self._confirm = confirmation_handler
        self._last_response: CharacterResponse | None = None
        self._last_skill_results: list[SkillResult] = []

    @property
    def privacy_mode(self) -> PrivacyMode:
        return self._privacy_mode

    @privacy_mode.setter
    def privacy_mode(self, mode: PrivacyMode) -> None:
        self._privacy_mode = mode

    @property
    def auto_memory_enabled(self) -> bool:
        return self._auto_memory_enabled

    @auto_memory_enabled.setter
    def auto_memory_enabled(self, enabled: bool) -> None:
        self._auto_memory_enabled = enabled

    @property
    def mood_manager(self) -> MoodManager:
        return self._mood

    @property
    def last_response(self) -> CharacterResponse | None:
        return self._last_response

    @property
    def history(self) -> list[ChatMessage]:
        return list(self._history)

    def clear_history(self) -> None:
        """Clear bounded conversation history."""
        self._history.clear()

    def cancel_active_turn(self) -> None:
        """Cancel the currently running turn, if any."""
        if self._active_token is not None:
            self._active_token.cancel()

    async def handle_user_message(self, user_text: str) -> AsyncIterator[LLMEvent]:
        """Process *user_text* as a new turn and stream LLMEvents."""
        self.cancel_active_turn()
        token = TurnCancellationToken()
        self._active_token = token
        turn_id = uuid4().hex

        await self._bus.publish(
            Event(
                name="conversation.turn_started",
                turn_id=turn_id,
                payload={"privacy_mode": self._privacy_mode.value},
            )
        )

        memory_texts: list[str] = []
        if self._memory_repo is not None:
            raw_memories = self._memory_repo.search(user_text, limit=5)
            filtered = CloudContextFilter.filter_memories(
                raw_memories, self._privacy_mode
            )
            memory_texts = [m.content for m in filtered]

        system_prompt = self._custom_system_prompt or self._character.build_system_prompt(
            mood=self._mood.state,
            memories=memory_texts,
            structured_output=self._structured_output,
        )

        request = LLMRequest(
            conversation_id=self._conversation_id,
            turn_id=turn_id,
            user_text=user_text,
            system_prompt=system_prompt,
            recent_context=list(self._history),
            retrieved_memories=memory_texts,
            available_tools=self._skills.list_schemas() if self._skills else [],
            privacy_mode=self._privacy_mode,
        )

        self._last_skill_results = []
        reply_parts: list[str] = []
        try:
            async for event in self._router.generate(request, cancel_token=token):
                if token.is_cancelled:
                    await self._bus.publish(
                        Event(name="conversation.turn_cancelled", turn_id=turn_id)
                    )
                    return
                if event.type == LLMEventType.TOOL_CALL and event.tool_name:
                    await self._bus.publish(
                        Event(
                            name="llm.tool_requested",
                            turn_id=turn_id,
                            payload={"tool": event.tool_name},
                        )
                    )
                    if self._skills is not None:
                        res = await self._skills.execute(
                            event.tool_name,
                            event.tool_arguments,
                            turn_id=turn_id,
                            confirm=self._confirm,
                        )
                        self._last_skill_results.append(res)
                elif event.type == LLMEventType.TOKEN and event.text_delta:
                    reply_parts.append(event.text_delta)
                    await self._bus.publish(
                        Event(
                            name="llm.response_chunk",
                            turn_id=turn_id,
                            payload={
                                "provider": event.provider_name,
                                "length": len(event.text_delta),
                            },
                        )
                    )
                yield event

            raw_reply = "".join(reply_parts).strip()
            # If tools ran and the model didn't speak yet, run one bounded follow-up turn
            if not raw_reply and self._last_skill_results and not token.is_cancelled:
                tool_summary = "; ".join(
                    f"ok={r.ok} output={r.output} error={r.error}"
                    for r in self._last_skill_results
                )
                followup_req = LLMRequest(
                    conversation_id=self._conversation_id,
                    turn_id=turn_id,
                    user_text=(
                        f"{user_text}\n[Tool result: {tool_summary}. "
                        "Reply naturally in character confirming what happened.]"
                    ),
                    system_prompt=system_prompt,
                    recent_context=list(self._history),
                    retrieved_memories=memory_texts,
                    available_tools=[],
                    privacy_mode=self._privacy_mode,
                )
                try:
                    async for f_event in self._router.generate(followup_req, cancel_token=token):
                        if token.is_cancelled:
                            return
                        if f_event.type == LLMEventType.TOKEN and f_event.text_delta:
                            reply_parts.append(f_event.text_delta)
                        yield f_event
                except ProviderError as exc:
                    logger.warning("Tool follow-up LLM failed (%s); using fallback reply.", exc)
                    fallback_text = "Done."
                    reply_parts.append(fallback_text)
                    yield LLMEvent(
                        type=LLMEventType.TOKEN,
                        turn_id=turn_id,
                        text_delta=fallback_text,
                        provider_name="fallback",
                    )
                    yield LLMEvent(
                        type=LLMEventType.COMPLETED,
                        turn_id=turn_id,
                        provider_name="fallback",
                    )
                raw_reply = "".join(reply_parts).strip()

            parsed = parse_character_response(raw_reply)
            self._last_response = parsed

            new_mood, mood_changed = self._mood.apply_response(parsed)
            if mood_changed:
                await self._bus.publish(
                    Event(
                        name="emotion.changed",
                        turn_id=turn_id,
                        payload={
                            "mood": new_mood.mood.value,
                            "intensity": new_mood.intensity,
                        },
                    )
                )

            if parsed.text:
                self._history.append(ChatMessage(role="user", content=user_text))
                self._history.append(ChatMessage(role="assistant", content=parsed.text))
                if len(self._history) > self._max_history_messages:
                    self._history = self._history[-self._max_history_messages :]

            if self._auto_memory_enabled and self._memory_repo is not None:
                candidates = self._memory_extractor.extract(
                    user_text,
                    conversation_id=self._conversation_id,
                    turn_id=turn_id,
                )
                for candidate in candidates:
                    await self._bus.publish(
                        Event(
                            name="memory.candidate_created",
                            turn_id=turn_id,
                            payload={"category": candidate.category.value},
                        )
                    )
                    try:
                        mem_id = self._memory_repo.add_memory(candidate)
                        await self._bus.publish(
                            Event(
                                name="memory.persisted",
                                turn_id=turn_id,
                                payload={"memory_id": mem_id},
                            )
                        )
                    except ValueError:
                        logger.warning("Rejected unsafe memory candidate in turn %s", turn_id)

            await self._bus.publish(
                Event(
                    name="llm.response_completed",
                    turn_id=turn_id,
                    payload={
                        "text": parsed.text,
                        "emotion": parsed.emotion.value,
                        "expression": parsed.expression,
                        "intensity": parsed.intensity,
                    },
                )
            )
        finally:
            if self._active_token is token:
                self._active_token = None
