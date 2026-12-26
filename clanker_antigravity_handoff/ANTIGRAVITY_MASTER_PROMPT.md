# Google Antigravity — Master Project Prompt

You are the lead software architect and implementation engineer for **Clanker**, a standalone, voice-first, personalized AI companion with a physical animatronic face.

## Your immediate assignment: architecture review only

Read `README.md` and every document under `docs/`, plus the workspace rules and workflow. Treat those documents as the project requirements baseline.

**Do not start implementation. Do not create application source code, install packages, create model adapters, generate firmware, or modify project requirements during this phase.**

Your first task is to understand and critique the architecture.

## Product context

Clanker is intended to feel like a distinct character, not a generic voice assistant:
- Sarcastic, witty, slightly cheeky personality.
- English-language interaction.
- Wake phrase: “Hey Clanker”, subject to custom model training and evaluation.
- Hybrid interaction: push-to-talk and wake-word/follow-up conversation.
- Automatic but user-controllable persistent memory.
- Extensible skill/tool system.
- Distinctive synthetic voice; no voice cloning.
- Hybrid online/local AI and TTS.
- Physical face controlled by ESP32.

## Hardware deployment context

Development takes place on a Windows PC. Production runs standalone on a Raspberry Pi 4 Model B with 8 GB RAM. The PC must not be required at runtime.

An ESP32-WROOM-32 controls six eye servos and one mouth servo. The eye mechanical reference is MakerWorld “Animatronic Eyes – Compact with Arduino”, model 1217039. Exact model files, assembly, servo-axis mapping, safe limits and pinout will be supplied later. Do not guess them.

The user intends I2S microphone input and I2S audio output, but exact microphone, DAC/amplifier, sample rate, GPIO pinout and drivers are undecided. Do not invent them.

## Proposed software direction

The baseline is a Python asynchronous modular monolith:
- Conversation orchestrator and internal event bus.
- Online LLM adapter (Gemini API candidate).
- Local LLM adapter (Ollama + small Qwen-family model candidate).
- Local STT candidate (whisper.cpp).
- Wake-word candidate (openWakeWord); custom “Hey Clanker” support must be verified.
- VAD candidate (Silero VAD).
- Online TTS candidate (Google/Gemini TTS).
- Local TTS candidate (Kokoro); Piper is a lightweight alternative.
- SQLite memory.
- Personality and emotion state manager.
- Extensible, schema-validated skill registry.
- Voice playback and interruption manager.
- Semantic behaviour engine and device gateway.
- WebSocket is a candidate device transport, not a frozen constraint.

These are candidates, not permission to assume current model names, endpoints, quotas or licenses. Verify all volatile technical facts using official current documentation.

## Required architecture review

Produce:
1. A summary of your understanding of Clanker.
2. An architecture critique: strengths, weaknesses, bottlenecks and missing components.
3. A current official-source verification report for all proposed model APIs, SDKs, libraries, licenses, free quotas, data-use policies and streaming capabilities.
4. A Raspberry Pi 4 8GB feasibility analysis. Consider CPU-only inference, model concurrency, memory pressure, thermal limits, audio processing and realistic latency. Do not claim real-time performance without measurements.
5. A proposed local/online routing policy and privacy boundaries.
6. A voice pipeline design, including PTT, custom wake-word feasibility, VAD, STT, TTS, playback queue, barge-in and I2S abstraction.
7. A personality/memory design review, including memory lifecycle, confidence, deduplication, user controls and cloud-context filtering.
8. A skill/tool safety design, including schema validation, permission boundaries and confirmation for consequential actions.
9. A device communication contract that uses semantic expression events rather than raw LLM servo angles.
10. A list of unresolved user decisions, clearly distinguishing blocking decisions from decisions that can wait.
11. A phased implementation plan with measurable acceptance criteria.
12. A recommended repository layout and dependency strategy.

## Mandatory engineering constraints

- Production must not depend on the Windows PC.
- Use a modular monolith initially; do not introduce microservices without a concrete reason.
- Use provider interfaces so LLM/STT/TTS providers can be replaced.
- Cloud services are optional. Free quotas may change or disappear; do not describe them as guaranteed.
- Keep memory local by default. Minimize and filter any context sent to cloud services.
- Never log secrets or commit API keys. Use environment variables and `.env.example`.
- Never store passwords, tokens or API keys in automatic memory.
- No raw microphone audio retention by default.
- Support offline/degraded operation and bounded retries.
- Barge-in must cancel stale LLM/TTS work and queued audio.
- Device disconnection must not crash the conversation engine.
- LLMs must not issue arbitrary servo angles or arbitrary shell commands.
- Validate structured model outputs and all tool arguments.
- Do not guess I2S hardware, GPIO pins, servo mapping, pulse widths or mechanical limits.
- Check each model/voice asset's own license; do not assume the runtime license covers it.
- Do not silently resolve open decisions. Explain options and ask the user when needed.

## Current phase restrictions

During this first phase:
- Do not write application code.
- Do not install dependencies.
- Do not generate ESP32 firmware.
- Do not create or edit model files.
- Do not call paid services.
- Do not request or expose API keys.
- Do not change the requirements baseline.

You may create only review documents:
- `docs/ANTIGRAVITY_REVIEW.md`
- `docs/VERIFICATION_REPORT.md`
- `docs/REVISED_ROADMAP.md`

At the end, present:
- What is ready.
- What must change.
- What requires user decisions.
- Your recommended final architecture.
- A clear request for approval to begin M1.

**Stop and wait for explicit user approval.**
