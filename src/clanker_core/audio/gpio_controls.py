"""Raspberry Pi 4 GPIO controls for Push-to-Talk button and PTT/Wake-Word switch."""

from collections.abc import Callable
import logging

from clanker_core.bus.event_bus import Event, EventBus

logger = logging.getLogger(__name__)


class PiGPIOController:
    """Reads Pi 4 GPIO 17 (PTT button) and GPIO 27 (PTT vs Wake-Word switch)."""

    def __init__(
        self,
        ptt_pin: int = 17,
        mode_switch_pin: int = 27,
        event_bus: EventBus | None = None,
        pin_reader: Callable[[int], bool] | None = None,
    ) -> None:
        self._ptt_pin = ptt_pin
        self._mode_pin = mode_switch_pin
        self._bus = event_bus or EventBus()
        self._pin_reader = pin_reader
        self._ptt_btn = None
        self._mode_sw = None
        self._last_ptt = False
        self._last_wake_mode: bool | None = None

    def start(self) -> bool:
        """Initialize gpiozero inputs (or custom pin_reader). Returns True if active."""
        if self._pin_reader is not None:
            return True
        try:
            from gpiozero import Button
        except ImportError:
            logger.info("gpiozero not installed; Pi GPIO controls disabled.")
            return False

        self._ptt_btn = Button(self._ptt_pin, pull_up=True, bounce_time=0.05)
        self._mode_sw = Button(self._mode_pin, pull_up=True, bounce_time=0.05)
        return True

    @property
    def is_ptt_pressed(self) -> bool:
        if self._pin_reader is not None:
            return bool(self._pin_reader(self._ptt_pin))
        return bool(self._ptt_btn and self._ptt_btn.is_pressed)

    @property
    def is_wake_word_mode(self) -> bool:
        """Return True when the mode switch is closed (Wake-Word), False for PTT."""
        if self._pin_reader is not None:
            return bool(self._pin_reader(self._mode_pin))
        return bool(self._mode_sw and self._mode_sw.is_pressed)

    async def poll(self) -> None:
        """Check pin states and emit audio.ptt_pressed / mode.changed on transitions."""
        ptt = self.is_ptt_pressed
        if ptt and not self._last_ptt:
            await self._bus.publish(Event(name="audio.ptt_pressed"))
        self._last_ptt = ptt

        wake_mode = self.is_wake_word_mode
        if self._last_wake_mode is None or wake_mode != self._last_wake_mode:
            self._last_wake_mode = wake_mode
            await self._bus.publish(
                Event(
                    name="mode.changed",
                    payload={"mode": "wake_word" if wake_mode else "push_to_talk"},
                )
            )

    def close(self) -> None:
        if self._ptt_btn is not None:
            self._ptt_btn.close()
        if self._mode_sw is not None:
            self._mode_sw.close()
