# System Architecture

## 1. Deployment topology

### Development
Windows PC runs the application and local model experiments. The Raspberry Pi is tested separately or remotely, but the PC is never a production dependency.

### Production
Raspberry Pi 4 (8 GB) runs the Python application, local audio processing, memory database, local fallback models where feasible, provider router, and device gateway. ESP32-WROOM-32 independently controls the face servos.

Online APIs are optional accelerators. Core device control, memory access, wake-word path, local STT/TTS fallback, and basic offline dialogue must not require cloud availability, subject to measured Pi capacity.

## 2. Logical architecture

```text
I2S microphone
    |
Audio capture / device abstraction
    |
Wake-word detector + VAD <---- Push-to-talk input
    |
STT provider (local first; optional cloud adapter)
    |
Conversation Orchestrator <---- SQLite memory retrieval
    |                         <---- Personality / mood state
    |
AI Provider Router
    |------------------|
Online LLM          Local LLM
    |------------------|
    |
Structured response stream
    |------------------------------|
Text / tool calls              Emotion / behaviour metadata
    |                              |
Speech controller             Behaviour engine
    |                              |
Online TTS / local TTS        Device gateway
    |                              |
Audio playback + analyzer     WebSocket (candidate)
    |                              |
I2S audio output               ESP32-WROOM-32
                                   |
                            6 eye servos + 1 mouth servo
```

## 3. Architectural style

Use a **modular monolith** initially. One Python process with asynchronous components is preferable to a fleet of microservices on a resource-constrained Pi.

Use:
- Python `asyncio` for concurrent tasks.
- Typed interfaces and Pydantic models (or equivalent) at module boundaries.
- An internal event bus for decoupled events.
- SQLite for durable local state.
- Provider adapters for all external services.
- Dependency injection/configuration for runtime selection.

FastAPI is optional for a later local management API. Do not add it solely for internal module communication.

## 4. Core subsystems

1. **Application lifecycle:** startup, shutdown, health state and supervised tasks.
2. **Audio I/O:** capture, playback, device selection, buffering and resampling.
3. **Interaction manager:** idle, listening, transcribing, thinking, speaking, interrupted and error states.
4. **STT manager:** local and optional online transcription adapters.
5. **Conversation orchestrator:** context assembly, provider invocation, tool loop and response delivery.
6. **AI router:** online/local selection, health checks, timeouts, fallback and cost/quotas policy.
7. **Personality engine:** identity prompt, traits, mood and delivery intent.
8. **Memory service:** extraction, persistence, retrieval and user controls.
9. **Voice service:** TTS provider selection, chunk scheduling and playback.
10. **Behaviour engine:** semantic expression events and idle behaviours.
11. **Skill manager:** registration, schema validation, permissions and execution.
12. **Device gateway:** transport, reconnect, command acknowledgement and capability discovery.

## 5. Provider routing policy

Default policy:
- Prefer configured online LLM when network/provider health is good and the request is permitted for cloud processing.
- Use local LLM when offline, cloud quota is exhausted, cloud errors/timeouts occur, or user has selected offline/privacy mode.
- Do not automatically send private memory or full conversation history to a cloud provider.
- Build a minimal cloud context from the current request and explicitly approved/relevant non-sensitive context.
- Make provider choice observable in logs/status, but never log secrets or full private prompts by default.

Fallback must be bounded: avoid infinite retry loops. Use timeouts, exponential backoff with jitter, circuit-breaker state and a single controlled fallback attempt.

## 6. Streaming and concurrency

The design should support:
- LLM text streaming where provider supports it.
- Sentence/phrase segmentation for incremental TTS.
- TTS audio chunks or complete utterances depending on provider capability.
- A playback queue with cancellation tokens/generation IDs.
- Barge-in: new user speech cancels current playback and invalidates stale queued chunks.
- Behaviour events can be emitted before the full response completes.
- Mouth movement derives from the actual playback signal, not from LLM-generated servo commands.

Do not claim true end-to-end streaming if an API only returns a completed audio object. Document each provider's actual streaming capabilities.

## 7. Resource management

Pi 4 is CPU- and memory-constrained. Do not assume all models can run concurrently.

Implement:
- Model/provider configuration profiles.
- Bounded queues and audio buffers.
- Lazy model loading where practical.
- Explicit model unload/disable options.
- CPU/RAM/temperature monitoring hooks.
- A benchmark harness for STT, LLM and TTS on the target Pi.
- Graceful degradation if local LLM or TTS cannot meet latency/memory targets.

## 8. Failure domains

- Cloud failure must not crash the application.
- ESP32 failure must not stop conversation or audio.
- Audio device loss must produce a recoverable error state.
- SQLite failure must not cause silent data corruption; use transactions and backups.
- A failed skill must return a structured error and not crash the orchestrator.
