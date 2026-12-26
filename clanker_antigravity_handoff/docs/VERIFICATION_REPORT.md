# Dependency, Model, API, and License Verification Report

**Access Date:** 2026-12-01  
**Target Environment:** Windows PC (dev) / Raspberry Pi 4 Model B 8 GB (prod, ARM64 CPU-only)

---

## 1. Cloud LLM & TTS (Google Gemini API)

| Component | Verified Details | Source URL |
|---|---|---|
| **Python SDK** | `google-genai` (`from google import genai`). Supports async/streaming (`generate_content_stream`) and native structured JSON outputs via `response_mime_type="application/json"` + `response_schema=<PydanticModel>`. | https://ai.google.dev/ |
| **Cloud LLM Models** | Current Gemini 3 family: `gemini-3.8-flash` (capable Flash), `gemini-3.5-flash-lite` (fast/low-latency, default candidate), `gemini-3-pro-preview` (heavy reasoning). Note: `gemini-2.5-flash` is deprecated/phased out. Exact active model IDs and per-project RPM/TPM/RPD limits must be read from config/env and checked in Google AI Studio Rate Limits. | https://aistudio.google.com/rate-limit |
| **Cloud TTS Models** | Dedicated TTS models: `gemini-3.8-flash-tts` (high-fidelity, expressive control, voice design, multi-speaker) and `gemini-3.8-flash-lite-tts` (efficiency-focused). Supports `speech_metadata`, inline vocal tags, and **streaming audio responses**. | https://ai.google.dev/ |
| **Free Tier & Quotas** | Free Tier ($0) is available for eligible models with strict per-project RPM, TPM, and RPD (resets midnight PT) limits; exceeding returns `429 RESOURCE_EXHAUSTED`. Not guaranteed permanent. | https://ai.google.dev/pricing |
| **Data-Use Policy** | **CRITICAL:** On the **Free Tier**, prompts, structured inputs, and outputs **may be reviewed by humans and used by Google to train/improve models** (except EEA/UK/Switzerland). On **Paid Tier** (linked billing), Google does **not** train on API data. | https://ai.google.dev/pricing |

**Architectural Impact:**
- Because Free Tier data may be used for training/human review, `CloudContextFilter` must strip personal memories, PII, and secrets by default unless the user explicitly opts in or uses a Paid Tier key.
- Streaming structured output (`response_schema`) lets `CharacterResponse` (`text`, `emotion`, `intensity`, `delivery`, `expression`) be parsed cleanly without fragile regexes.

---

## 2. Local LLM (Ollama + Qwen Family)

| Component | Verified Details | Source URL |
|---|---|---|
| **Runtime** | Ollama (`MIT` license). Exposes local HTTP API (`/api/chat`) supporting streaming and native tool/function calling. | https://ollama.com/ |
| **Candidate Models** | Small dense Qwen models (`qwen2.5:0.5b`, `1.5b`, `3b`, `qwen3:0.6b`, `1.7b`, `4b`). Native tool-calling templates baked into Ollama. | https://ollama.com/library/qwen3 |
| **License** | **Apache 2.0** for small/medium dense Qwen2.5 and Qwen3 weights (verify per tag via `ollama show <model> --license`). | https://qwen.ai/ |

**Architectural Impact:**
- On Pi 4 (8 GB RAM, CPU-only), models above ~3B–4B Q4 will contend heavily with whisper.cpp, Kokoro/Piper, and OS overhead. Benchmarking `qwen2.5:1.5b` / `qwen3:1.7b` vs `3b`/`4b` on actual Pi 4 hardware is mandatory in M6.

---

## 3. Speech-to-Text & VAD (`whisper.cpp` + `Silero VAD`)

| Component | Verified Details | Source URL |
|---|---|---|
| **whisper.cpp** | `ggml-org/whisper.cpp` — **MIT License**. Supports quantized models (`q5_0`, `q4_K_M`) and built-in `--vad` flag with GGML Silero VAD (`ggml-silero-v5.1.2.bin`). Expects **16 kHz mono 16-bit PCM**. | https://github.com/ggml-org/whisper.cpp |
| **Silero VAD** | `snakers4/silero-vad` — **MIT License**. ~1–2 MB model, <1 ms per chunk on single CPU thread, zero telemetry. Expects **16 kHz mono float32 PCM**. | https://github.com/snakers4/silero-vad |

**Architectural Impact:**
- Both are permissively licensed (MIT) and well-suited for Pi 4 ARM64 CPU execution, provided audio capture normalizes/resamples to 16 kHz mono PCM.

---

## 4. Wake-Word (`openWakeWord`)

| Component | Verified Details | Source URL |
|---|---|---|
| **Core Framework** | `dscripka/openWakeWord` — **Apache 2.0 License** for Python source code and ONNX/TFLite inference pipeline. | https://github.com/dscripka/openWakeWord |
| **Pre-trained & Custom Models** | **LICENSING CAVEAT:** Default pre-trained models are **CC-BY-NC-SA 4.0** (Non-Commercial) due to upstream ACAV100M dataset restrictions. Custom-trained models inherit CC-BY-NC-SA 4.0 if trained with default restricted feature sets; clean synthetic/TTS training avoids this. | https://github.com/dscripka/openWakeWord |
| **Custom "Hey Clanker"** | No pretrained "Hey Clanker" model exists. Official Colab notebook has experienced dependency bit-rot; local community trainers (e.g., `kinder85/openwakeword-train`) generate `.onnx`/`.tflite` via synthetic TTS + negative samples. | https://github.com/dscripka/openWakeWord |

**Architectural Impact:**
- Personal/non-commercial use is fine, but if Clanker is ever distributed commercially, custom wake-word training must avoid ACAV100M-derived features and verify `melspectrogram.onnx` / `embedding_model.onnx` provenance.

---

## 5. Local TTS (`Kokoro 82M` & `Piper`)

| Component | Verified Details | Source URL |
|---|---|---|
| **Kokoro 82M** | StyleTTS 2 + ISTFTNet vocoder. Model weights licensed under **Apache 2.0** (permissive, commercial-friendly with attribution). | https://huggingface.co/hexgrad/Kokoro-82M |
| **Piper (OHF-Voice)** | Active development moved from archived `rhasspy/piper` (MIT) to `OHF-Voice/piper1-gpl` (**GPL-3.0-or-later**). | https://github.com/OHF-Voice/piper1-gpl |
| **Piper Voice Models** | **CRITICAL:** Engine license does NOT cover voice weights. Each `.onnx` voice has its own `MODEL_CARD` license (many are CC0/CC-BY-4.0, but Lessac-derived voices carry non-commercial restrictions). | https://github.com/OHF-Voice/piper1-gpl |

**Architectural Impact:**
- Kokoro 82M has the cleanest license (Apache 2.0) and best expressiveness, but may be CPU-heavy on Pi 4.
- Piper is fast on Pi 4 CPU, but requires auditing the chosen voice's `MODEL_CARD` and noting GPL-3.0-or-later if using `piper1-gpl` in a distributed binary.

---

## 6. Summary License & Risk Matrix

| Dependency | License | Commercial Safe? | Pi 4 CPU Risk |
|---|---|---|---|
| `google-genai` / Gemini API | Proprietary / API Terms | Yes (Paid Tier recommended for privacy) | None (Cloud) |
| Ollama + Qwen2.5/Qwen3 | MIT + Apache 2.0 | Yes | **High** (RAM/thermal/TPS) |
| `whisper.cpp` | MIT | Yes | **Medium** (use `tiny`/`base` quantized) |
| `silero-vad` | MIT | Yes | **Low** (<1 ms/chunk) |
| `openWakeWord` | Apache 2.0 (code) / **CC-BY-NC-SA 4.0** (default models) | Only if custom-trained cleanly | **Low** |
| `Kokoro 82M` | Apache 2.0 | Yes | **Medium-High** (benchmark RTF) |
| `Piper` (`piper1-gpl`) | **GPL-3.0-or-later** (engine) + per-voice license | Depends on voice `MODEL_CARD` & GPL | **Low** (fast on Pi CPU) |
