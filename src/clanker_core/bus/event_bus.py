"""Decoupled, typed internal EventBus for Clanker subsystems."""

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
import logging
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class Event(BaseModel):
    """Versioned internal event published on the EventBus."""

    event_id: str = Field(default_factory=lambda: uuid4().hex)
    version: int = 1
    name: str
    turn_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict[str, Any] = Field(default_factory=dict)


EventHandler = Callable[[Event], Awaitable[None]]


class EventBus:
    """Asynchronous publish/subscribe bus with isolated subscriber error handling."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventHandler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: EventHandler) -> None:
        """Register an async *handler* for *event_name* (or '*' for all events)."""
        if handler not in self._subscribers[event_name]:
            self._subscribers[event_name].append(handler)

    def unsubscribe(self, event_name: str, handler: EventHandler) -> None:
        """Remove a previously registered *handler*."""
        handlers = self._subscribers.get(event_name)
        if handlers and handler in handlers:
            handlers.remove(handler)

    async def publish(self, event: Event) -> None:
        """Publish *event* to matching and wildcard subscribers concurrently."""
        handlers = list(self._subscribers.get(event.name, ())) + list(
            self._subscribers.get("*", ())
        )
        if not handlers:
            return

        results = await asyncio.gather(
            *(self._invoke(handler, event) for handler in handlers),
            return_exceptions=False,
        )
        _ = results

    async def _invoke(self, handler: EventHandler, event: Event) -> None:
        try:
            await handler(event)
        except Exception:
            logger.exception("Event handler %r failed for event %s", handler, event.name)
