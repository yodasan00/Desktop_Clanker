"""Tests for M4 semantic device contracts, BehaviourEngine, DeviceGateway, and transports."""

import json

import pytest

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.device.behaviour import BehaviourEngine
from clanker_core.device.gateway import DeviceGateway
from clanker_core.device.models import (
    DeviceValidationError,
    ExpressionCommand,
    ExpressionPreset,
    SpeakingLevelCommand,
    validate_device_payload,
)
from clanker_core.device.transport import (
    SerialDeviceTransport,
    SimulatedDeviceTransport,
    WebSocketDeviceTransport,
)
from clanker_core.personality.models import CharacterResponse, MoodLabel


def test_validate_device_payload_rejects_raw_servo_fields() -> None:
    with pytest.raises(DeviceValidationError):
        validate_device_payload({"type": "expression", "servo": 0, "angle": 90})

    with pytest.raises(DeviceValidationError):
        validate_device_payload({"type": "expression", "intensity": 2.5})

    cmd = validate_device_payload(
        {"type": "expression", "turn_id": "t1", "preset": "curious", "intensity": 0.7}
    )
    assert isinstance(cmd, ExpressionCommand)
    assert cmd.preset == ExpressionPreset.CURIOUS


async def test_behaviour_and_gateway_forward_expressions_and_speaking_level() -> None:
    bus = EventBus()
    transport = SimulatedDeviceTransport()
    gateway = DeviceGateway(transport=transport, event_bus=bus)
    behaviour = BehaviourEngine(event_bus=bus)

    assert await gateway.connect() is True

    await bus.publish(Event(name="conversation.turn_started", turn_id="t-1"))
    await behaviour.express_response(
        "t-1",
        CharacterResponse(
            text="Oh really?",
            emotion=MoodLabel.AMUSED,
            intensity=0.8,
            expression="smirk",
        ),
    )
    await bus.publish(Event(name="playback.level", turn_id="t-1", payload={"level": 0.65}))

    exprs = [c for c in transport.sent_commands if isinstance(c, ExpressionCommand)]
    levels = [c for c in transport.sent_commands if isinstance(c, SpeakingLevelCommand)]

    assert [e.preset for e in exprs] == [ExpressionPreset.CURIOUS, ExpressionPreset.SMIRK]
    assert exprs[1].turn_id == "t-1"
    assert len(levels) == 1
    assert levels[0].level == 0.65


async def test_gateway_survives_disconnect_without_crashing() -> None:
    bus = EventBus()
    events: list[str] = []

    async def on_ev(ev: Event) -> None:
        events.append(ev.name)

    bus.subscribe("*", on_ev)

    transport = SimulatedDeviceTransport()
    gateway = DeviceGateway(transport=transport, event_bus=bus)
    await gateway.connect()

    transport.simulate_disconnect()
    ok = await gateway.send(ExpressionCommand(turn_id="t-2", preset=ExpressionPreset.IDLE))
    assert ok is False
    assert "device.disconnected" in events


async def test_websocket_transport_sends_json_and_handles_close() -> None:
    sent_messages: list[str] = []

    class _FakeWS:
        async def send(self, msg: str) -> None:
            sent_messages.append(msg)

        async def close(self) -> None:
            pass

    async def fake_factory(_url: str):
        return _FakeWS()

    ws_transport = WebSocketDeviceTransport(ws_factory=fake_factory)
    await ws_transport.connect()
    assert ws_transport.is_connected is True

    ok = await ws_transport.send_command(
        ExpressionCommand(turn_id="t-ws", preset=ExpressionPreset.AMUSED)
    )
    assert ok is True
    data = json.loads(sent_messages[0])
    assert data["preset"] == "amused"
    assert data["turn_id"] == "t-ws"
    await ws_transport.disconnect()
    assert ws_transport.is_connected is False


async def test_serial_transport_sends_newline_json() -> None:
    written: list[bytes] = []

    class _FakeSerial:
        def write(self, data: bytes) -> int:
            written.append(data)
            return len(data)

        def close(self) -> None:
            pass

    serial_transport = SerialDeviceTransport(
        port="COM4", serial_factory=lambda _p, _b: _FakeSerial()
    )
    await serial_transport.connect()
    assert serial_transport.is_connected is True

    ok = await serial_transport.send_command(
        SpeakingLevelCommand(turn_id="t-ser", level=0.5)
    )
    assert ok is True
    assert written[0].endswith(b"\n")
    assert json.loads(written[0].decode("utf-8"))["level"] == 0.5
    await serial_transport.disconnect()
    assert serial_transport.is_connected is False


async def test_behaviour_infers_expression_on_response_completed() -> None:
    bus = EventBus()
    transport = SimulatedDeviceTransport()
    gateway = DeviceGateway(transport=transport, event_bus=bus)
    _behaviour = BehaviourEngine(event_bus=bus)
    await gateway.connect()

    await bus.publish(
        Event(
            name="llm.response_completed",
            turn_id="t-expr",
            payload={"text": "Haha, well, hope you enjoy that.", "emotion": "neutral", "expression": "idle"},
        )
    )
    exprs = [c for c in transport.sent_commands if isinstance(c, ExpressionCommand)]
    assert len(exprs) == 1
    assert exprs[0].preset == ExpressionPreset.AMUSED
