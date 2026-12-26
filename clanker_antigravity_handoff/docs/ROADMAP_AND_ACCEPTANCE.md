# Roadmap and Acceptance Criteria

Implementation must be incremental. Each milestone must have tests, documentation and a working demo before moving on.

## M0 — Architecture review (no application implementation)
Deliver:
- Architecture critique.
- Dependency and model/API verification report with official links and access date.
- Pi 4 feasibility and resource-risk report.
- Open-decision register.
- Revised implementation plan.
Acceptance:
- User reviews and explicitly approves the plan.
- No application source code is created during M0.

## M1 — Text AI foundation
Scope:
- Python package skeleton.
- Configuration and logging.
- LLM provider interface.
- Gemini adapter and Ollama adapter, after verification.
- Provider router and streaming conversation.
- Terminal interface for testing.
Acceptance:
- Can converse through terminal.
- Can switch provider.
- Handles provider timeout and offline state.
- Streaming works where supported.
- No secrets in source or logs.
- Tests use mocked providers and do not require live API keys.

## M2 — Personality and memory
Scope:
- Character identity configuration.
- Validated response schema.
- Mood state manager.
- SQLite schema/migrations.
- Memory extraction, deduplication and retrieval.
- Memory inspect/edit/delete/disable controls.
Acceptance:
- Character style is consistent in test conversations.
- Invalid metadata falls back safely.
- Memories survive restart.
- Memory controls work.
- Secrets are rejected by memory filter.

## M3 — Audio and voice
Scope:
- I2S audio abstraction.
- PTT.
- VAD.
- STT adapter.
- Wake-word experiment for “Hey Clanker”.
- Online/local TTS adapters.
- Playback queue and cancellation.
Acceptance:
- PTT voice round-trip works.
- Wake-word false accept/reject rates are measured.
- TTS provider fallback works.
- Barge-in cancels current playback.
- No raw audio retention by default.
- Actual I2S hardware assumptions are documented.

## M4 — Behaviour and ESP32 gateway
Scope:
- Semantic expression events.
- Device gateway and transport.
- Simulated device for PC tests.
- Playback amplitude/speaking-level events.
- ESP32 integration after mechanical mapping supplied.
Acceptance:
- AI continues if device disconnects.
- Invalid commands are rejected.
- Expression events correlate with conversation turn.
- No final servo mapping before user supplies mechanical details.

## M5 — Skills
Scope:
- Skill registry.
- JSON schema validation.
- Permission system.
- Initial harmless skills such as clock and weather (only after provider/data source choice).
Acceptance:
- Unknown tools rejected.
- Invalid arguments rejected.
- Skill timeouts handled.
- Consequential actions require confirmation.

## M6 — Raspberry Pi production
Scope:
- Install/runtime packaging.
- Local model benchmark and selection.
- CPU/RAM/temperature measurements.
- Audio startup/device recovery.
- systemd service and logs.
- Offline test suite.
Acceptance:
- Boots and runs without development PC.
- Survives network outage.
- Recovers from cloud/device/audio failures.
- Resource use measured under representative load.
- Model choices justified by benchmark results.

## General definition of done
- Automated tests pass.
- Type/lint checks pass where configured.
- Public interfaces documented.
- Errors are actionable and do not leak secrets.
- No unapproved hardware assumptions.
- User approves milestone before next milestone begins.
