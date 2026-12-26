"""DeviceTransport protocol, SimulatedDeviceTransport, SerialDeviceTransport, and WebSocketDeviceTransport."""

import asyncio
from collections.abc import Awaitable, Callable
import logging
from typing import Any, Protocol, runtime_checkable

from clanker_core.device.models import DeviceCommand

logger = logging.getLogger(__name__)


@runtime_checkable
class DeviceTransport(Protocol):
    """Transport-neutral interface to the ESP32 face controller."""

    @property
    def is_connected(self) -> bool: ...

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def send_command(self, command: DeviceCommand) -> bool: ...


class SimulatedDeviceTransport:
    """In-memory simulated ESP32 transport for Windows PC dev and tests."""

    def __init__(self, fail_connect: bool = False) -> None:
        self._connected = False
        self._fail_connect = fail_connect
        self.sent_commands: list[DeviceCommand] = []

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self) -> None:
        if self._fail_connect:
            self._connected = False
            raise ConnectionError("Simulated device connection failed.")
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    def simulate_disconnect(self) -> None:
        """Force a mid-session disconnect for resilience tests."""
        self._connected = False

    async def send_command(self, command: DeviceCommand) -> bool:
        if not self._connected:
            return False
        self.sent_commands.append(command)
        return True


class WebSocketDeviceTransport:
    """WebSocket client transport to ESP32 (lazy-imports websockets)."""

    def __init__(
        self,
        url: str = "ws://localhost:8765/ws",
        connect_timeout_s: float = 5.0,
        ws_factory: Callable[[str], Awaitable[Any]] | None = None,
    ) -> None:
        self._url = url
        self._timeout_s = connect_timeout_s
        self._ws_factory = ws_factory
        self._ws: Any | None = None

    @property
    def is_connected(self) -> bool:
        return self._ws is not None

    async def connect(self) -> None:
        if self._ws_factory is not None:
            self._ws = await self._ws_factory(self._url)
            return
        try:
            import websockets
        except ImportError as exc:
            raise RuntimeError(
                "websockets is not installed. Install with `pip install .[device]`."
            ) from exc
        self._ws = await websockets.connect(self._url, open_timeout=self._timeout_s)

    async def disconnect(self) -> None:
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None

    async def send_command(self, command: DeviceCommand) -> bool:
        if self._ws is None:
            return False
        try:
            await self._ws.send(command.model_dump_json())
            return True
        except Exception as exc:
            logger.warning("WebSocket send failed: %s", exc)
            await self.disconnect()
            return False


class SerialDeviceTransport:
    """USB/UART serial newline-JSON transport to ESP32 (lazy-imports pyserial)."""

    def __init__(
        self,
        port: str,
        baudrate: int = 115200,
        serial_factory: Callable[[str, int], Any] | None = None,
    ) -> None:
        self._port = port
        self._baudrate = baudrate
        self._serial_factory = serial_factory
        self._ser: Any | None = None

    @property
    def is_connected(self) -> bool:
        return self._ser is not None

    async def connect(self) -> None:
        if self._serial_factory is not None:
            self._ser = await asyncio.to_thread(
                self._serial_factory, self._port, self._baudrate
            )
            return
        try:
            import serial
        except ImportError as exc:
            raise RuntimeError(
                "pyserial is not installed. Install with `pip install .[device]`."
            ) from exc
        self._ser = await asyncio.to_thread(
            serial.Serial, self._port, self._baudrate, timeout=0.5, write_timeout=0.5
        )
        # Allow ESP32 auto-reset to settle
        await asyncio.sleep(1.5)

    async def disconnect(self) -> None:
        if self._ser is not None:
            try:
                await asyncio.to_thread(self._ser.close)
            except Exception:
                pass
            self._ser = None

    async def send_command(self, command: DeviceCommand) -> bool:
        if self._ser is None:
            return False
        payload = (command.model_dump_json() + "\n").encode("utf-8")
        try:
            await asyncio.to_thread(self._ser.write, payload)
            return True
        except Exception as exc:
            logger.warning("Serial send failed: %s", exc)
            await self.disconnect()
            return False
