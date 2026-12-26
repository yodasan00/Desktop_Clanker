"""Typed personality profile, mood state, and CharacterResponse parser."""

from enum import Enum
import json
import re

from pydantic import BaseModel, Field, ValidationError


class MoodLabel(str, Enum):
    """Bounded emotional states for Clanker."""

    NEUTRAL = "neutral"
    CURIOUS = "curious"
    AMUSED = "amused"
    EXCITED = "excited"
    CONFUSED = "confused"
    ANNOYED = "annoyed"
    SLEEPY = "sleepy"
    CONCERNED = "concerned"


class MoodState(BaseModel):
    """Clanker's bounded fictional emotional state."""

    mood: MoodLabel = MoodLabel.NEUTRAL
    intensity: float = Field(default=0.3, ge=0.0, le=1.0)
    energy: float = Field(default=0.6, ge=0.0, le=1.0)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class CharacterResponse(BaseModel):
    """Validated structured output returned by the LLM."""

    text: str
    emotion: MoodLabel = MoodLabel.NEUTRAL
    intensity: float = Field(default=0.3, ge=0.0, le=1.0)
    delivery: str = "neutral"
    expression: str = "idle"


class CharacterProfile(BaseModel):
    """Config-driven character identity and prompt builder."""

    name: str = "Clanker"
    creator: str = "Yaad"
    traits: list[str] = Field(
        default_factory=lambda: ["sarcastic", "witty", "slightly cheeky", "curious"]
    )
    boundaries: list[str] = Field(
        default_factory=lambda: [
            "Never be needlessly hostile, demeaning, or abusive.",
            "Do not fabricate memories or claim certainty when unsure.",
            "Use plain, everyday English—short, punchy sentences with no big words or technical jargon.",
            "Sound like a witty, sarcastic friend—no sci-fi robot cliches (no 'processing', 'circuits', or 'beep boop') and no robotic stiffness.",
            "Whenever the user asks you to play/stop music, change volume, check the time, or set a timer, always call the matching tool instead of pretending you did it.",
        ]
    )

    def build_system_prompt(
        self,
        mood: MoodState,
        memories: list[str] | None = None,
        structured_output: bool = True,
    ) -> str:
        """Assemble the character system prompt with current mood and memories."""
        traits_str = ", ".join(self.traits)
        boundaries_str = " ".join(self.boundaries)
        parts = [
            f"You are {self.name}, a physical desktop AI companion created by {self.creator}.",
            f"Personality traits: {traits_str}.",
            f"Guidelines: {boundaries_str}",
            (
                f"Current internal mood: {mood.mood.value} "
                f"(intensity={mood.intensity:.2f}, energy={mood.energy:.2f})."
            ),
        ]
        if memories:
            mem_lines = "\n".join(f"- {m}" for m in memories)
            parts.append(f"Relevant user memories:\n{mem_lines}")
        if structured_output:
            parts.append(
                'Respond with JSON matching: '
                '{"text": "<reply>", "emotion": "neutral|curious|amused|excited|confused|annoyed|sleepy|concerned", '
                '"intensity": 0.0-1.0, "delivery": "<style>", "expression": "<preset>"}.'
            )
        return "\n\n".join(parts)


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def parse_character_response(raw_text: str) -> CharacterResponse:
    """Parse *raw_text* into a CharacterResponse, falling back to neutral defaults."""
    stripped = raw_text.strip()
    if not stripped:
        return CharacterResponse(text="")

    candidate = stripped
    fence_match = _JSON_FENCE_RE.search(stripped)
    if fence_match:
        candidate = fence_match.group(1)

    try:
        data = json.loads(candidate)
        if isinstance(data, dict) and "text" in data:
            return CharacterResponse.model_validate(data)
    except (json.JSONDecodeError, ValidationError):
        pass

    # Fallback: speak the raw text with neutral defaults
    return CharacterResponse(
        text=stripped,
        emotion=MoodLabel.NEUTRAL,
        intensity=0.3,
        delivery="neutral",
        expression="idle",
    )
