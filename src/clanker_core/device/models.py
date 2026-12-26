"""Semantic device command contracts (no raw servo angles or GPIO pins)."""

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class GazeTarget(str, Enum):
    """High-level semantic gaze directions."""

    USER = "user"
    LEFT = "left"
    RIGHT = "right"
    UP = "up"
    DOWN = "down"
    IDLE_WANDER = "idle_wander"


class ExpressionPreset(str, Enum):
    """Named facial expression presets interpreted by the ESP32."""

    IDLE = "idle"
    NEUTRAL = "neutral"
    CURIOUS = "curious"
    AMUSED = "amused"
    EXCITED = "excited"
    CONFUSED = "confused"
    ANNOYED = "annoyed"
    SLEEPY = "sleepy"
    CONCERNED = "concerned"
    BLINK = "blink"
    SMIRK = "smirk"
    SIDE_GLANCE = "side_glance"


class ExpressionCommand(BaseModel):
    """Semantic facial expression request correlated with a conversation turn."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(default=1, ge=1, le=1)
    type: Literal["expression"] = "expression"
    turn_id: str = ""
    preset: ExpressionPreset = ExpressionPreset.NEUTRAL
    intensity: float = Field(default=0.5, ge=0.0, le=1.0)
    gaze: GazeTarget = GazeTarget.USER
    duration_ms: int = Field(default=900, ge=50, le=10000)


class SpeakingLevelCommand(BaseModel):
    """Normalized mouth-opening level derived from played audio RMS."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(default=1, ge=1, le=1)
    type: Literal["speaking_level"] = "speaking_level"
    turn_id: str = ""
    level: float = Field(default=0.0, ge=0.0, le=1.0)


class HeartbeatCommand(BaseModel):
    """Keepalive ping sent to the ESP32."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(default=1, ge=1, le=1)
    type: Literal["heartbeat"] = "heartbeat"
    seq: int = Field(default=0, ge=0)


DeviceCommand = ExpressionCommand | SpeakingLevelCommand | HeartbeatCommand

_FORBIDDEN_HARDWARE_KEYS = frozenset(
    {"servo", "servos", "angle", "angles", "pin", "gpio", "pwm", "pulse_us", "channel"}
)


class DeviceValidationError(ValueError):
    """Raised when an outgoing or incoming device payload is invalid or unsafe."""


def validate_device_payload(raw: dict[str, Any]) -> DeviceCommand:
    """Validate *raw* into a semantic DeviceCommand, rejecting raw servo/hardware fields."""
    if not isinstance(raw, dict):
        raise DeviceValidationError("Device payload must be a JSON object.")

    forbidden = _FORBIDDEN_HARDWARE_KEYS.intersection(raw.keys())
    if forbidden:
        raise DeviceValidationError(
            f"Forbidden hardware/servo keys in semantic payload: {sorted(forbidden)}"
        )

    cmd_type = raw.get("type")
    try:
        if cmd_type == "expression":
            return ExpressionCommand.model_validate(raw)
        if cmd_type == "speaking_level":
            return SpeakingLevelCommand.model_validate(raw)
        if cmd_type == "heartbeat":
            return HeartbeatCommand.model_validate(raw)
    except ValidationError as exc:
        raise DeviceValidationError(f"Invalid device command: {exc}") from exc

    raise DeviceValidationError(f"Unknown device command type: {cmd_type!r}")
