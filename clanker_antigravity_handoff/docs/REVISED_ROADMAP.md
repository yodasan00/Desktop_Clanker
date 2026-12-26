# Revised Implementation Roadmap & Acceptance Criteria

**Status:** Proposed in M0 Review — Awaiting User Approval  
**Rule:** Each milestone requires passing automated tests, updated docs, and explicit user sign-off before starting the next.

---

## M0 — Architecture Review (Current Phase — Complete)
- **Deliverables:** `ANTIGRAVITY_REVIEW.md`, `VERIFICATION_REPORT.md`, `REVISED_ROADMAP.md`, workspace `.agents/` rules & skill.
- **Acceptance:** User reviews and explicitly approves starting M1. Zero application code written.

---

## M1 — Text AI Foundation (Next)
- **Scope:**
  - `pyproject.toml` with optional extras (`[dev]`, `[cloud]`, `[local]`), `.env.example`, `.gitignore` updates.
  - Pydantic Settings configuration & secret-redacting structured logging.
  - `EventBus` and `LLMProvider` protocol + `TurnCancellationToken`.
  - `GeminiLLMProvider` (`google-genai` SDK, streaming + structured output) and `OllamaLLMProvider` (streaming).
  - `AIRouter` with privacy mode (`strict_local`, `cloud_filtered`, `cloud_full`), circuit breaker, and bounded single fallback.
  - Terminal CLI chat loop for interactive testing.
- **Acceptance:**
  - Terminal chat works with provider switching and streaming output.
  - Simulated timeout/429 triggers bounded fallback without crashing.
  - `pytest` suite passes 100% offline using mocked providers (no live API keys required).

---

## M2 — Personality and Memory
- **Scope:**
  - Config-driven Clanker character prompt & bounded `MoodState` manager.
  - Validated `CharacterResponse` schema with neutral fallback on parse error.
  - SQLite repository with schema migrations, transactions, and `SecretFilter`.
  - Post-turn memory extraction, deduplication, `CloudContextFilter`, and CLI controls (`list`, `search`, `edit`, `delete`, `disable`).
- **Acceptance:**
  - Character tone and mood transitions remain bounded across multi-turn tests.
  - Secrets (API keys/passwords) are rejected by `SecretFilter` and never persisted or sent to cloud.
  - Memories persist across restarts and can be edited/deleted.

---

## M3 — Audio and Voice (PC Prototype First, Pi I2S Configurable)
- **Scope:**
  - `AudioCaptureBackend` & `AudioPlaybackBackend` interfaces + `16 kHz` resampler.
  - Push-to-Talk (PTT), `Silero VAD`, and `whisper.cpp` STT adapter.
  - Custom `"Hey Clanker"` `openWakeWord` training experiment & FAR/FRR benchmark.
  - Local-only TTS (`PiperTTSProvider` and `KokoroTTSProvider` behind `TTSProvider`, with optional local Kokoro → Piper fallback).
  - `AudioPlaybackQueue` with `turn_id` cancellation and barge-in interruption.
- **Acceptance:**
  - PTT voice round-trip works end-to-end on Windows PC.
  - Barge-in cancels queued audio and active LLM/TTS tasks within <250 ms.
  - No raw microphone audio saved to disk by default.

---

## M4 — Behaviour & ESP32 Gateway
- **Scope:**
  - `BehaviourEngine` mapping `CharacterResponse` + idle timers to `ExpressionEvent`.
  - `PlaybackAnalyzer` emitting normalized `speaking_level` (`0.0–1.0`) from played audio RMS.
  - `DeviceGateway` + `SimulatedDeviceTransport` (PC) + `WebSocketDeviceTransport`.
  - ESP32 firmware in `clanker/` **only after** user supplies mechanical model, axis mapping, and pinout.
- **Acceptance:**
  - AI conversation continues cleanly if device disconnects/reconnects.
  - Malformed or out-of-range commands are rejected.
  - Zero guessed servo mappings or GPIO pins prior to user hardware handoff.

---

## M5 — Skills & Safety
- **Scope:**
  - `SkillRegistry`, JSON Schema argument validation, `PermissionLevel` enforcement, and timeouts.
  - Confirmation flow for consequential actions.
  - Initial harmless skills (e.g., local clock/timer, weather after user chooses provider).
- **Acceptance:**
  - Unknown tools and invalid arguments are rejected with structured errors.
  - Skill timeouts/exceptions never crash the orchestrator.

---

## M6 — Raspberry Pi 4 Production & Benchmarking
- **Scope:**
  - Pi 4 ARM64 packaging, `systemd` service, and I2S ALSA configuration (using user's selected hardware).
  - Benchmark harness measuring cold start, RAM, CPU, temperature, and latency for `whisper.cpp`, `Ollama` (Qwen 1.5B–4B), `Kokoro`, and `Piper`.
  - Network-loss, audio-device-loss, and power-recovery tests.
- **Acceptance:**
  - Runs standalone on Pi 4 without Windows PC.
  - Final local model/TTS profile is justified by recorded Pi 4 benchmark numbers.
