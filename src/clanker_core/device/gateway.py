"""Resilient DeviceGateway managing connection, validation, and non-blocking sends."""

import asyncio
import logging

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.device.models import (
    DeviceCommand,
    DeviceValidationError,
    HeartbeatCommand,
    SpeakingLevelCommand,
    validate_device_payload,
)
from clanker_core.device.transport import DeviceTransport

logger = logging.getLogger(__name__)


class DeviceGateway:
    """Forwards validated semantic commands to ESP32 without blocking or crashing AI."""

    def __init__(
        self,
        transport: DeviceTransport,
        event_bus: EventBus | None = None,
        reconnect_max_s: float = 10.0,
    ) -> None:
        self._transport = transport
        self._bus = event_bus or EventBus()
        self._reconnect_max_s = reconnect_max_s
        self._seq = 0
        self._was_connected = False

        self._bus.subscribe("device.expression_requested", self._on_expression_event)
        self._bus.subscribe("playback.level", self._on_playback_level)

    @property
    def is_connected(self) -> bool:
        return self._transport.is_connected

    async def connect(self, max_attempts: int = 1) -> bool:
        """Attempt connection with bounded exponential backoff. Never raises."""
        delay = 0.25
        for attempt in range(max(1, max_attempts)):
            try:
                await self._transport.connect()
                self._was_connected = True
                await self._bus.publish(Event(name="device.connected"))
                return True
            except Exception as exc:
                logger.warning(
                    "Device connect attempt %d/%d failed: %s",
                    attempt + 1,
                    max_attempts,
                    exc,
                )
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(min(delay, self._reconnect_max_s))
                    delay = min(delay * 2, self._reconnect_max_s)
        await self._emit_disconnected()
        return False

    async def disconnect(self) -> None:
        await self._transport.disconnect()
        await self._emit_disconnected()

    async def send_raw(self, raw_payload: dict) -> bool:
        """Validate *raw_payload* and send it; rejects invalid/raw-servo commands."""
        cmd = validate_device_payload(raw_payload)
        return await self.send(cmd)

    async def send(self, command: DeviceCommand) -> bool:
        """Send *command* if connected. Never raises on transport failure."""
        if not self._transport.is_connected:
            await self._emit_disconnected()
            return False
        try:
            ok = await self._transport.send_command(command)
            if not ok:
                await self._emit_disconnected()
            return ok
        except Exception as exc:
            logger.warning("Device send error: %s", exc)
            await self._emit_disconnected()
            return False

    async def send_heartbeat(self) -> bool:
        """Send a periodic heartbeat ping."""
        self._seq += 1
        return await self.send(HeartbeatCommand(seq=self._seq))

    async def _emit_disconnected(self) -> None:
        if self._was_connected:
            self._was_connected = False
            await self._bus.publish(Event(name="device.disconnected"))

    async def _on_expression_event(self, event: Event) -> None:
        try:
            payload = {"version": 1, "type": "expression", "turn_id": event.turn_id or "", **event.payload}
            cmd = validate_device_payload(payload)
            await self.send(cmd)
        except DeviceValidationError as exc:
            logger.warning("Rejected invalid expression event: %s", exc)

    async def _on_playback_level(self, event: Event) -> None:
        level = float(event.payload.get("level", 0.0))
        level = max(0.0, min(1.0, level))
        await self.send(
            SpeakingLevelCommand(turn_id=event.turn_id or "", level=level)
        )
