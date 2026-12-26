"""Core LLM provider interfaces, payloads, and cancellation primitives."""

import asyncio
from collections.abc import AsyncIterator
from enum import Enum
from typing import Any, Protocol, runtime_checkable
from uuid import uuid4

from pydantic import BaseModel, Field

from clanker_core.config.settings import PrivacyMode


class TurnCancellationToken:
    """Cooperative cancellation token scoped to a single conversational turn."""

    def __init__(self) -> None:
        self._event = asyncio.Event()

    def cancel(self) -> None:
        """Signal cancellation for the associated turn."""
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        return self._event.is_set()

    async def wait(self) -> None:
        """Wait until cancelled."""
        await self._event.wait()


class ChatMessage(BaseModel):
    """Single message in conversation history."""

    role: str
    content: str


class LLMRequest(BaseModel):
    """Typed request passed to an LLMProvider."""

    conversation_id: str = Field(default_factory=lambda: uuid4().hex)
    turn_id: str = Field(default_factory=lambda: uuid4().hex)
    user_text: str
    system_prompt: str = (
        "You are Clanker, a sarcastic, witty, slightly cheeky AI companion. "
        "Keep replies concise and conversational."
    )
    recent_context: list[ChatMessage] = Field(default_factory=list)
    retrieved_memories: list[str] = Field(default_factory=list)
    available_tools: list[dict[str, Any]] = Field(default_factory=list)
    privacy_mode: PrivacyMode = PrivacyMode.CLOUD_FILTERED


class LLMEventType(str, Enum):
    """Stream event types emitted by an LLMProvider."""

    TOKEN = "token"
    TOOL_CALL = "tool_call"
    COMPLETED = "completed"
    ERROR = "error"


class LLMEvent(BaseModel):
    """Single event yielded by an LLMProvider stream."""

    type: LLMEventType
    turn_id: str
    text_delta: str = ""
    tool_name: str | None = None
    tool_arguments: dict[str, Any] | None = None
    provider_name: str = ""
    error_message: str | None = None


class ProviderError(RuntimeError):
    """Base error for LLM provider failures."""


class ProviderTimeoutError(ProviderError):
    """Raised when a provider exceeds its configured timeout."""


class ProviderRateLimitError(ProviderError):
    """Raised when a provider rejects a request due to rate/quota limits."""


@runtime_checkable
class LLMProvider(Protocol):
    """Protocol implemented by all online and local LLM adapters."""

    name: str
    is_cloud: bool

    def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        """Yield LLMEvent items for *request*."""
        ...

    async def health_check(self) -> bool:
        """Return True if the provider is currently reachable and configured."""
        ...
