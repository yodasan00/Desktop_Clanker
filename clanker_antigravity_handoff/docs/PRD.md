# Product Requirements Document (PRD)

## 1. Product summary

Clanker is a personalized, voice-driven, physically embodied AI companion. It combines conversational intelligence, a distinctive sarcastic character, persistent user memory, expressive speech, extensible skills, and a mechanical face.

It is not intended to be merely a conventional smart speaker or a text chatbot.

## 2. Confirmed product decisions

| Area | Decision |
|---|---|
| Product name | Clanker |
| Personality direction | Sarcastic, witty, slightly cheeky; never needlessly hostile |
| Primary language | English |
| Wake phrase | “Hey Clanker” (must be validated/trained; do not assume a pretrained model exists) |
| Interaction | Hybrid: push-to-talk and wake-word/voice conversation |
| Memory | Automatic extraction, with user review/correction/deletion |
| Capabilities | Extensible skills/tools |
| Development host | Windows PC |
| Production host | Raspberry Pi 4 Model B, 8 GB |
| Face controller | ESP32-WROOM-32 |
| Face actuators | Six eye servos and one mouth servo |
| AI topology | Hybrid local + online |
| Online LLM direction | Gemini API, subject to current model/API/free-tier verification |
| Local LLM direction | Ollama with a small Qwen-family model, subject to Pi benchmarking |
| STT direction | whisper.cpp local candidate |
| Wake-word direction | openWakeWord candidate; custom phrase feasibility to be tested |
| VAD direction | Silero VAD candidate |
| Online TTS direction | Google/Gemini TTS candidate, subject to current API verification |
| Local TTS direction | Kokoro candidate; Piper as lightweight fallback candidate |
| Persistent storage | SQLite |
| Device communication | WebSocket candidate; transport must be isolated behind an interface |
| Audio hardware | I2S microphone and I2S output path planned; exact parts/pins are undecided |

## 3. Product goals

1. Provide natural voice conversations with low perceived latency.
2. Preserve a consistent, recognizable character identity.
3. Retain useful user memories across restarts.
4. Work in a degraded but useful offline mode.
5. Use online inference when available for stronger capabilities.
6. Support both push-to-talk and wake-word interaction.
7. Express conversational state through a future mechanical face.
8. Allow new skills to be added without rewriting the conversation engine.
9. Run standalone on the Raspberry Pi in production, without requiring the development PC.

## 4. Non-functional goals

- Resilient to internet loss and cloud provider errors.
- Responsive and interruptible speech playback.
- Bounded CPU, RAM, disk and thermal usage on Pi 4.
- Clear module boundaries and automated tests.
- Secure credential handling.
- Privacy-conscious memory and cloud prompt filtering.
- Recover cleanly from microphone, speaker, network or ESP32 disconnection.

## 5. Functional requirements

### FR-01 Conversation
- Accept transcribed user utterances.
- Maintain bounded conversation context.
- Stream generated text where supported.
- Support provider selection and fallback.
- Support tool/skill requests using validated structured arguments.

### FR-02 Interaction
- Support push-to-talk.
- Support wake phrase “Hey Clanker”, subject to custom wake-word validation.
- Detect speech start/end.
- Support configurable follow-up conversation window.
- Allow interruption while Clanker is speaking.
- Provide a way to disable microphone listening.

### FR-03 Voice
- Convert speech to text locally in the baseline offline path.
- Generate online speech when available.
- Generate offline speech when online TTS is unavailable.
- Maintain a consistent character style as closely as different TTS voices permit.
- Queue and cancel audio safely.
- Publish playback-level/timing events to the behaviour layer.

### FR-04 Personality and behaviour
- Maintain a stable identity and conversational style.
- Track a bounded, explicit emotional state.
- Produce structured emotion and expression metadata.
- Keep expression decisions separate from servo angle calculations.

### FR-05 Memory
- Extract candidate memories from conversations.
- Classify memories and record provenance/confidence.
- Deduplicate and update existing memories.
- Retrieve only relevant memories.
- Allow listing, correction, deletion and disabling automatic memory.
- Never store secrets such as passwords or API tokens.

### FR-06 Skills
- Discover registered skills.
- Validate tool arguments against schemas.
- Apply permissions and confirmation rules.
- Return structured results and errors.
- Keep skill execution isolated from LLM-generated arbitrary code.

### FR-07 Device integration
- Provide a transport-neutral device gateway.
- Send named expression/animation commands, not arbitrary unbounded servo angles from the LLM.
- Tolerate device disconnection without stopping AI conversation.
- Defer exact servo mapping until mechanical details are supplied.

## 6. User experience principles

- Sarcasm should be playful and context-sensitive, not insulting or abusive.
- Do not speak over the user; support barge-in/interruption.
- Do not fabricate memories or claim certainty where confidence is low.
- If offline, be transparent about reduced capability without repeatedly apologizing.
- Do not silently perform consequential actions.
