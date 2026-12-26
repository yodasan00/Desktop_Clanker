# Antigravity Architecture Review — Clanker

**Review Date:** 2026-12-01  
**Baseline Reviewed:** `README.md`, `ANTIGRAVITY_MASTER_PROMPT.md`, `.agents/rules/00-project-guardrails.md`, `.agents/workflows/architecture-review.md`, and all 10 documents under `docs/`.  
**Status:** M0 Architecture Review Complete — **Awaiting User Approval for M1**.

---

## 1. Executive Summary of Understanding

Clanker is a standalone, voice-first, physically embodied AI companion with a sarcastic, witty, slightly cheeky personality.
- **Production Target:** Raspberry Pi 4 Model B (8 GB RAM) running a Python `asyncio` modular monolith, paired over a replaceable transport (WebSocket candidate) with an ESP32-WROOM-32 driving 7 servos (6 eye servos based on MakerWorld #1217039 + 1 mouth servo).
- **Development Host:** Windows PC for rapid iteration and benchmarking; **never** required in production.
- **Hybrid AI & Voice:** Local-first audio pipeline (I2S mic → Wake-word/PTT → Silero VAD → `whisper.cpp` STT), hybrid LLM routing (Gemini API online / Ollama + small Qwen offline), hybrid TTS (Gemini TTS online / Kokoro 82M or Piper offline), SQLite persistent memory with user controls, schema-validated skills, and semantic expression events to the ESP32.

---

## 2. Architecture Critique

### Strengths
1. **Modular Monolith on Pi 4:** Avoiding microservices eliminates IPC overhead, container bloat, and multi-process memory duplication on an 8 GB ARM SBC.
2. **Semantic Device Boundary:** Keeping the LLM strictly at the semantic `ExpressionEvent` / `CharacterResponse` level (and mouth movement tied to actual audio playback RMS, not LLM text) prevents unsafe servo commands and decouples AI logic from mechanical calibration.
3. **Strict Hardware Non-Assumption Policy:** Deferring I2S pins, codecs, sample rates, and servo-axis mappings until hardware is selected/supplied prevents brittle, throwaway code.
4. **Provider Interfaces & Graceful Degradation:** `LLMProvider`, `STTProvider`, `TTSProvider`, `MemoryRepository`, and `DeviceTransport` protocols make cloud/local fallback and PC-side mocking clean.

### Weaknesses, Bottlenecks & Missing Components
1. **Concurrent Model Memory & CPU Contention on Pi 4 (Missing Resource Arbiter):** Running `openWakeWord` + `Silero VAD` + `whisper.cpp` + `Ollama (Qwen)` + `Kokoro 82M` simultaneously on a 4-core Cortex-A72 will cause severe RAM pressure, swap thrashing, and thermal throttling. The architecture needs an explicit **Model Lifecycle / Resource Profile** (e.g., unloading or keeping STT/TTS mutually exclusive or using Piper instead of Kokoro when Ollama is loaded).
2. **Gemini Free Tier Privacy Conflict:** `ARCHITECTURE.md` permits online routing with filtered context, while `VERIFICATION_REPORT.md` confirms Google's Free Tier allows human review and model training on inputs/outputs. The routing policy must explicitly distinguish **Free Tier** vs **Paid Tier** keys.
3. **Resampling & Clock-Domain Mismatch:** `whisper.cpp` and `Silero VAD` require **16 kHz mono PCM**, whereas I2S DACs/TTS engines often output **22.05 kHz / 24 kHz / 48 kHz**. An explicit `AudioResampler` stage is needed in the Audio I/O subsystem.
4. **Missing Turn-Cancellation Token Propagation:** `MODULE_CONTRACTS.md` specifies `turn_id` correlation, but needs an explicit `asyncio.Event` / `CancellationToken` passed into `LLMProvider.generate()`, `TTSProvider.synthesize()`, and `AudioPlaybackQueue` so barge-in aborts in-flight HTTP/Ollama streams immediately rather than waiting for them to finish.
5. **Existing `clanker/` PlatformIO Skeleton:** The workspace already contains `clanker/platformio.ini` (`esp32dev`, `ESP32Servo`). Firmware development must remain frozen until mechanical mapping is supplied, and the existing `clanker/` folder should be respected in the repo layout.

---

## 3. Raspberry Pi 4 (8 GB) Feasibility Analysis

The Pi 4B has a quad-core ARM Cortex-A72 (1.5–1.8 GHz, no NPU/GPU acceleration for LLMs) and 8 GB LPDDR4.

| Workload | Estimated RAM | CPU / Latency Risk | Mitigation |
|---|---|---|---|
| OS + Python Monolith + SQLite | ~400–600 MB | Low | Standard `asyncio` loop, bounded queues |
| `Silero VAD` + `openWakeWord` (always-on) | ~100–200 MB | Low (~5–15% of 1 core) | Run in dedicated audio thread/executor |
| `whisper.cpp` (`tiny.en` or `base.en` Q5_0) | ~150–400 MB | Medium (~0.5–2.5s for short utterance) | Use `tiny.en`/`base.en` quantized; unload or keep resident |
| `Ollama` + `Qwen2.5-1.5B` / `Qwen3-1.7B` (Q4) | ~1.5–2.5 GB | **High** (~4–10 tok/s CPU-only) | Use small context (`2048` tokens), short prompts, or cloud-primary |
| `Kokoro 82M` vs `Piper` | ~300–600 MB (Kokoro) / ~100 MB (Piper) | **High** (Kokoro) / **Low** (Piper) | Benchmark Kokoro RTF on Pi 4; default to **Piper** if RTF > 0.8 |

**Feasibility Verdict:**
- **Cloud-Primary + Local Audio (Recommended Daily Profile):** Pi 4 handles I2S audio, VAD, `openWakeWord`, `whisper.cpp` (`tiny.en`/`base.en`), SQLite, and `Piper` (or Gemini TTS) comfortably within ~1.5–2 GB RAM and responsive latency.
- **Full Offline Profile:** Feasible with `qwen2.5:1.5b` / `qwen3:1.7b` + `whisper.cpp tiny.en` + `Piper`, but expect **3–8+ seconds** time-to-first-audio. Must be measured in M6 before committing to a model size.

---

## 4. Proposed Local/Online Routing Policy & Privacy Boundaries

1. **Privacy Modes (User-Configurable):**
   - `strict_local`: Never call cloud LLM or cloud TTS.
   - `cloud_filtered` (Default): Allow cloud LLM/TTS only after `CloudContextFilter` strips secrets, sensitive memories (`sensitivity != public`), and full raw history.
   - `cloud_full` (Opt-in, Paid Tier recommended): Allows richer non-secret memory context.
2. **Free-Tier Guardrail:** If configured for Gemini Free Tier, display a clear startup warning and enforce `CloudContextFilter` strictly (no personal memories sent by default).
3. **Bounded Fallback:** Cloud timeout (e.g., 8s TTFT) or `429`/`5xx` → circuit breaker opens for cooldown (e.g., 60s) → single controlled fallback to local `Ollama` / `Piper`.

---

## 5. Voice Pipeline & Barge-In Design

- **State Machine:** `IDLE` → `LISTENING` (PTT or Wake-word) → `TRANSCRIBING` → `THINKING` → `SPEAKING` → `FOLLOW_UP` (configurable window, e.g., 5s) → `IDLE`. Any state can transition to `INTERRUPTED` or `ERROR`.
- **I2S Abstraction:** `AudioCaptureBackend` and `AudioPlaybackBackend` behind interfaces (`sounddevice` / `pyaudio` on Windows dev; ALSA/I2S on Pi). Internal canonical format: **16 kHz, 16-bit mono PCM** for capture/VAD/STT; resampled on output if the DAC requires 44.1/48 kHz.
- **Barge-In:** While `SPEAKING`, VAD (or PTT press) triggers `TurnCancellationToken.cancel()`, immediately:
  1. Drops `AudioPlaybackQueue` chunks with old `turn_id`.
  2. Cancels active TTS/LLM `asyncio.Task`.
  3. Emits `playback.interrupted` and neutral `ExpressionEvent` to ESP32.
- **Mouth Sync:** `PlaybackAnalyzer` computes RMS amplitude over 20–30 ms windows of *actually played* audio and emits `playback.level` (`0.0–1.0`) to `DeviceGateway`.

---

## 6. Personality, Memory & Skill Safety Design

- **Structured Output & Fallback:** Request JSON matching `CharacterResponse` (`text`, `emotion`, `intensity`, `delivery`, `expression`). On parse/validation failure, emit `text` with `emotion=neutral`, `intensity=0.3`, `expression=idle`.
- **Memory Lifecycle:** Async post-turn extraction → `SecretFilter` (regex/entropy check rejecting keys, tokens, passwords) → deduplication/merge in SQLite → `sensitivity` tag (`private` by default, `shareable` only if non-PII). Full CLI/API controls: `list`, `search`, `edit`, `delete`, `disable_auto_memory`.
- **Skill Safety:** Allowlisted `SkillRegistry`, Pydantic/JSON-Schema argument validation, `PermissionLevel` (`read_only`, `side_effect_confirm`, `blocked`), per-skill timeout (e.g., 10s), and no `eval`/`exec`/arbitrary shell execution.

---

## 7. Device Communication Contract

- Transport-neutral `DeviceTransport` (`WebSocketDeviceTransport` candidate, plus `SimulatedDeviceTransport` for Windows PC dev).
- Messages are versioned JSON (`version: 1`) with `turn_id` correlation:
  - `expression`: `{version, type, turn_id, preset, intensity, gaze, duration_ms}`
  - `speaking_level`: `{version, type, turn_id, level}` (throttled ~20–30 Hz while speaking)
  - `heartbeat` / `ack`: detects disconnect without blocking the AI loop.

---

## 8. Recommended Repository Layout & Dependency Strategy

```text
Desktop_Clanker/
├── .agents/                  # Workspace rules & skills
├── clanker/                  # Existing PlatformIO ESP32 firmware (frozen until M4+)
├── clanker_antigravity_handoff/ # Handoff & review docs
├── src/clanker_core/         # Python 3.11+ modular monolith
│   ├── config/               # Pydantic Settings + .env.example
│   ├── bus/                  # Typed asyncio EventBus
│   ├── orchestrator/         # State machine & turn cancellation
│   ├── providers/            # LLM (Gemini, Ollama), STT (whisper.cpp), TTS (Gemini, Kokoro, Piper)
│   ├── audio/                # Capture, playback, VAD, wake-word, RMS analyzer
│   ├── personality/          # Character config, mood state, CharacterResponse schema
│   ├── memory/               # SQLite repo, migrations, secret filter, cloud filter
│   ├── skills/               # Registry, schema validator, permissions
│   └── device/               # DeviceGateway, SimulatedDevice, WebSocketTransport
├── tests/                    # pytest + pytest-asyncio (mocked providers, no live keys)
└── pyproject.toml            # uv / pip dependency groups: [core], [dev], [pi-audio], [local-ai]
```

---

## 9. Unresolved User Decisions

### Blocking Before M3/M4 (Not Blocking M1–M2)
1. **I2S Microphone & DAC/Amplifier Parts + GPIO Pinout** (Blocks M3 hardware audio; M1–M2 use PC/text, M3 can prototype on Windows mic/speaker).
2. **Eye & Mouth Mechanical Files + Servo-Axis Mapping** (Blocks M4 physical ESP32 firmware; M4 starts with `SimulatedDeviceTransport`).

### Non-Blocking / Can Decide During Milestones
3. **Gemini API Tier (Free vs Paid)** — Determines default `CloudContextFilter` strictness (M1).
4. **Local TTS Preference (`Piper` vs `Kokoro 82M`)** — User decided **local-only TTS** (no Cloud TTS); final choice between Kokoro and Piper pending Pi 4 RTF benchmark (M3/M6).
5. **Custom Wake-Word ("Hey Clanker") Training Dataset** — Needed for M3 wake-word evaluation.
6. **Piper Voice Selection & License Audit** — Needed if Piper is chosen (M3).

---

## 10. Approval Request

**What is ready:** Workspace rules and `architecture-review` skill are installed; all APIs, models, and licenses are verified; Pi 4 feasibility and module contracts are defined.  
**What requires your decision:** Confirm if you approve this architecture and the revised roadmap (`docs/REVISED_ROADMAP.md`) so we can begin **M1 — Text AI Foundation** (Python package skeleton, config, `LLMProvider`, Gemini + Ollama adapters, router, and terminal chat with mocked tests).
