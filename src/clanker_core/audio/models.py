"""Typed audio, speech, TTS, and interaction-state models."""

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field


class InteractionState(str, Enum):
    """State machine states for voice interaction."""

    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    FOLLOW_UP = "follow_up"
    INTERRUPTED = "interrupted"
    ERROR = "error"


class AudioSource(str, Enum):
    """How a user speech turn was triggered."""

    PUSH_TO_TALK = "push_to_talk"
    WAKE_WORD = "wake_word"
    FOLLOW_UP = "follow_up"


class AudioFormat(BaseModel):
    """PCM audio stream format parameters."""

    sample_rate: int = 16000
    channels: int = 1
    sample_width_bytes: int = 2


class Transcript(BaseModel):
    """Result returned by an STTProvider."""

    text: str
    language: str | None = "en"
    confidence: float | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    ended_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source: AudioSource = AudioSource.PUSH_TO_TALK


class TTSRequest(BaseModel):
    """Synthesis request sent to a local TTSProvider."""

    request_id: str = Field(default_factory=lambda: uuid4().hex)
    turn_id: str = ""
    text: str
    voice_profile: str = "default"
    emotion: str = "neutral"
    delivery_instructions: str = ""
    language: str = "en"


class AudioChunk(BaseModel):
    """Single synthesized audio chunk with turn correlation."""

    request_id: str
    turn_id: str = ""
    sequence: int = 0
    sample_rate: int = 22050
    channels: int = 1
    encoding: str = "pcm_s16le"
    payload: bytes = b""
    is_final: bool = False
