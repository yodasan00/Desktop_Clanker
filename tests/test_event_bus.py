"""Tests for the internal async EventBus."""

from clanker_core.bus.event_bus import Event, EventBus


async def test_event_bus_pub_sub_and_wildcard() -> None:
    bus = EventBus()
    received: list[str] = []

    async def on_specific(event: Event) -> None:
        received.append(f"specific:{event.name}")

    async def on_any(event: Event) -> None:
        received.append(f"any:{event.name}")

    bus.subscribe("conversation.turn_started", on_specific)
    bus.subscribe("*", on_any)

    await bus.publish(Event(name="conversation.turn_started", turn_id="t1"))
    assert received == [
        "specific:conversation.turn_started",
        "any:conversation.turn_started",
    ]


async def test_event_bus_isolates_handler_errors() -> None:
    bus = EventBus()
    ok_called = False

    async def failing_handler(_event: Event) -> None:
        raise RuntimeError("boom")

    async def healthy_handler(_event: Event) -> None:
        nonlocal ok_called
        ok_called = True

    bus.subscribe("test.event", failing_handler)
    bus.subscribe("test.event", healthy_handler)

    await bus.publish(Event(name="test.event"))
    assert ok_called is True
