# Technology Stack and Selection Policy

## 1. Baseline candidates

| Layer | Candidate | Status |
|---|---|---|
| Runtime | Python 3.11+ | Proposed baseline; verify library compatibility |
| Async runtime | asyncio | Preferred |
| Configuration | Pydantic Settings / environment variables | Proposed |
| Local LLM runtime | Ollama | Candidate |
| Local LLM | Small Qwen-family instruct model | Benchmark required |
| Cloud LLM | Google Gemini API | Candidate; verify current model IDs and API |
| STT | whisper.cpp | Candidate |
| Wake word | openWakeWord | Candidate; custom phrase required |
| VAD | Silero VAD | Candidate |
| Cloud TTS | Google/Gemini TTS API | Candidate; verify current product/API |
| Local TTS | Kokoro 82M | Candidate; benchmark Pi |
| Lightweight TTS | Piper | Candidate; verify selected voice license |
| Database | SQLite | Selected |
| Semantic retrieval | Start with SQL/FTS; optional sqlite-vec later | Deferred |
| Device transport | WebSocket | Candidate; keep replaceable |
| API/UI | FastAPI, optional | Deferred until needed |
| Tests | pytest + pytest-asyncio | Proposed |
| Data validation | Pydantic | Proposed |

## 2. Critical model/API verification rule

Model names, API endpoints, SDKs, free quotas, data-use terms and preview status change. Before implementation, Antigravity must check official documentation and record:
- Exact current model identifier.
- Supported API and SDK.
- Supported input/output modalities.
- Streaming support and limitations.
- Region/account availability.
- Free-tier quota and rate limits, if any.
- Data retention and training/use policy.
- Terms and license for local model weights and voice assets.

Do not use speculative or stale model names from earlier conversational notes. Do not invent a permanent free tier. Treat all cloud free quotas as variable and non-guaranteed.

## 3. Local model selection

Do not hard-code a single local model. Provide configuration for model name, context size and runtime options. Benchmark at least one very small model and one larger candidate on:
- Cold start time.
- Warm tokens/second.
- Peak RAM.
- CPU load and temperature.
- Tool-call/structured-output reliability.
- Quality on representative Clanker conversations.

The final Pi profile must be selected from measurements, not parameter count alone.

## 4. Licensing

For every model, voice, dataset and library, record:
- License name and URL.
- Commercial-use permissions if relevant.
- Attribution obligations.
- Redistribution restrictions.
- Voice/model-specific license (do not assume it matches the engine license).

No asset should be included in a distributable build until its license is checked.

## 5. Audio hardware abstraction

The user intends to use I2S microphone input and I2S audio output, but has not selected exact components. Keep hardware-specific configuration outside business logic. Do not invent I2S pin mappings, codec/DAC/amplifier, sample rate, channel count or driver. Provide a configurable audio backend and document assumptions as unresolved.
