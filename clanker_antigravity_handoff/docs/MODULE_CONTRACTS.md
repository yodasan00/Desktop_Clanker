# Module Contracts and Event Schemas

Use typed, versioned contracts. Exact class names may change during architecture review, but responsibilities and data boundaries must remain.

## 1. Core interfaces

```python
from typing import Protocol, AsyncIterator

class LLMProvider(Protocol):
    async def generate(self, request: "LLMRequest") -> AsyncIterator["LLMEvent"]: ...

class STTProvider(Protocol):
    async def transcribe(self, audio: "AudioInput") -> "Transcript": ...

class TTSProvider(Protocol):
    async def synthesize(self, request: "TTSRequest") -> AsyncIterator["AudioChunk"]: ...

class MemoryRepository(Protocol):
    async def add_memory(self, item: "MemoryItem") -> str: ...
    async def search(self, query: str, limit: int = 5) -> list["MemoryItem"]: ...

class Skill(Protocol):
    name: str
    description: str
    input_schema: dict
    async def execute(self, arguments: dict) -> "SkillResult": ...

class DeviceTransport(Protocol):
    async def connect(self) -> None: ...
    async def send_expression(self, event: "ExpressionEvent") -> None: ...
```

## 2. Suggested typed payloads

### Transcript
- `text: str`
- `language: str | None`
- `confidence: float | None`
- `started_at`, `ended_at`
- `source: push_to_talk | wake_word | follow_up`

### LLMRequest
- `conversation_id`
- `user_text`
- `recent_context`
- `retrieved_memories` (filtered)
- `personality_context`
- `available_tools`
- `privacy_mode`
- `response_mode`

### LLMEvent
- `type: token | tool_call | completed | error`
- `text_delta`
- `tool_name`
- `tool_arguments`
- `provider_metadata` (sanitized)

### CharacterResponse
- `text`
- `emotion` (enum)
- `intensity` (0.0–1.0)
- `delivery` (semantic hints, not raw low-level TTS parameters)
- `expression` (named preset)
- `tool_calls` (if any)

### TTSRequest
- `text`
- `voice_profile`
- `emotion`
- `delivery_instructions`
- `language`
- `request_id`

### AudioChunk
- `request_id`
- `sequence`
- `sample_rate`
- `channels`
- `encoding`
- `payload`
- `is_final`

### ExpressionEvent
- `event_version`
- `request_id`
- `emotion`
- `intensity`
- `gaze_target`
- `expression_preset`
- `speaking_state`
- `expires_at` or duration

Do not pass arbitrary servo angles from the LLM. Semantic expression events are interpreted by a calibrated device-side or behaviour-side mapping.

## 3. Internal event names

Use versioned, namespaced events:
- `audio.wake_detected`
- `audio.ptt_pressed`
- `audio.speech_started`
- `audio.speech_ended`
- `speech.transcribed`
- `conversation.turn_started`
- `conversation.turn_cancelled`
- `llm.response_started`
- `llm.response_chunk`
- `llm.tool_requested`
- `llm.response_completed`
- `memory.candidate_created`
- `memory.persisted`
- `emotion.changed`
- `tts.chunk_ready`
- `playback.started`
- `playback.level`
- `playback.interrupted`
- `device.connected`
- `device.disconnected`
- `device.expression_requested`
- `skill.started`
- `skill.completed`
- `skill.failed`

## 4. Cancellation and correlation

Every conversational turn must have a unique `turn_id`. Audio/TTS chunks and expression events must carry the same correlation ID. On barge-in:
1. Mark the active turn cancelled.
2. Cancel LLM/TTS tasks where possible.
3. Clear stale queued audio.
4. Ignore late chunks from the cancelled turn.
5. Return to listening state.

## 5. Structured output

Use strict schemas and validate all LLM-produced structured metadata. If parsing fails, recover the text response where possible and use neutral emotion/default expression. Never let malformed model output reach device control.
