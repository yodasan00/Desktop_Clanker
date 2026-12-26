"""Semantic BehaviourEngine mapping conversation/mood events to expressions."""

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.device.models import ExpressionPreset, GazeTarget
from clanker_core.personality.models import CharacterResponse

_PRESET_MAP: dict[str, ExpressionPreset] = {p.value: p for p in ExpressionPreset}


def infer_expression_from_text(text: str) -> tuple[ExpressionPreset, float]:
    """Lightweight heuristic mapping plain-text replies to eye expressions."""
    low = text.lower()
    if any(w in low for w in ("sleep", "tired", "nap", "yawn")):
        return ExpressionPreset.SLEEPY, 0.7
    if any(w in low for w in ("ugh", "seriously", "annoy", "blame", "weep", "ridiculous")):
        return ExpressionPreset.ANNOYED, 0.75
    if any(w in low for w in ("haha", "lol", "well,", "hope you", "oh,", "fun")):
        return ExpressionPreset.AMUSED, 0.75
    if "?" in text:
        return ExpressionPreset.CURIOUS, 0.7
    if "!" in text:
        return ExpressionPreset.EXCITED, 0.75
    return ExpressionPreset.NEUTRAL, 0.5


class BehaviourEngine:
    """Translates conversation turns and mood changes into semantic ExpressionEvents."""

    def __init__(self, event_bus: EventBus) -> None:
        self._bus = event_bus
        self._bus.subscribe("conversation.turn_started", self._on_turn_started)
        self._bus.subscribe("emotion.changed", self._on_emotion_changed)
        self._bus.subscribe("llm.response_completed", self._on_response_completed)
        self._bus.subscribe("playback.interrupted", self._on_interrupted)

    async def express_response(
        self, turn_id: str, response: CharacterResponse
    ) -> None:
        """Emit a semantic expression request for a parsed CharacterResponse."""
        preset = _PRESET_MAP.get(
            response.expression.lower(),
            _PRESET_MAP.get(response.emotion.value, ExpressionPreset.NEUTRAL),
        )
        await self._emit_expression(
            turn_id=turn_id,
            preset=preset,
            intensity=response.intensity,
            gaze=GazeTarget.USER,
            duration_ms=1200,
        )

    async def _on_turn_started(self, event: Event) -> None:
        await self._emit_expression(
            turn_id=event.turn_id or "",
            preset=ExpressionPreset.CURIOUS,
            intensity=0.5,
            gaze=GazeTarget.USER,
            duration_ms=800,
        )

    async def _on_emotion_changed(self, event: Event) -> None:
        mood_str = str(event.payload.get("mood", "neutral")).lower()
        intensity = float(event.payload.get("intensity", 0.5))
        preset = _PRESET_MAP.get(mood_str, ExpressionPreset.NEUTRAL)
        await self._emit_expression(
            turn_id=event.turn_id or "",
            preset=preset,
            intensity=max(0.0, min(1.0, intensity)),
            gaze=GazeTarget.USER,
            duration_ms=1100,
        )

    async def _on_response_completed(self, event: Event) -> None:
        expr_str = str(event.payload.get("expression", "idle")).lower()
        emotion_str = str(event.payload.get("emotion", "neutral")).lower()
        intensity = float(event.payload.get("intensity", 0.5))
        text = str(event.payload.get("text", ""))

        if expr_str != "idle" and expr_str in _PRESET_MAP:
            preset = _PRESET_MAP[expr_str]
        elif emotion_str != "neutral" and emotion_str in _PRESET_MAP:
            preset = _PRESET_MAP[emotion_str]
        else:
            preset, intensity = infer_expression_from_text(text)

        if preset != ExpressionPreset.NEUTRAL:
            await self._emit_expression(
                turn_id=event.turn_id or "",
                preset=preset,
                intensity=max(0.0, min(1.0, intensity)),
                gaze=GazeTarget.USER,
                duration_ms=1800,
            )

    async def _on_interrupted(self, event: Event) -> None:
        await self._emit_expression(
            turn_id=event.turn_id or "",
            preset=ExpressionPreset.NEUTRAL,
            intensity=0.3,
            gaze=GazeTarget.USER,
            duration_ms=400,
        )

    async def _emit_expression(
        self,
        turn_id: str,
        preset: ExpressionPreset,
        intensity: float,
        gaze: GazeTarget,
        duration_ms: int,
    ) -> None:
        await self._bus.publish(
            Event(
                name="device.expression_requested",
                turn_id=turn_id,
                payload={
                    "preset": preset.value,
                    "intensity": intensity,
                    "gaze": gaze.value,
                    "duration_ms": duration_ms,
                },
            )
        )
