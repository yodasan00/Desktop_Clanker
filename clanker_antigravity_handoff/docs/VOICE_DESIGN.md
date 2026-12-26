# Voice and Audio Design

## 1. Voice identity

Clanker's voice is a distinctive fictional character voice, not a clone of a real person's voice.

Confirmed direction:
- English.
- Sarcastic, witty and slightly cheeky delivery.
- Distinctive synthetic/mechanical character texture, but intelligible.
- One recognizable voice identity across emotional states.
- Emotions should change delivery, not randomly switch voice identity.

Exact pitch, accent, timbre and final voice profile remain tunable. Do not assume an accent has been selected.

## 2. Audio interaction modes

### Push-to-talk
A physical or software PTT action begins capture. Release or VAD endpointing ends capture. PTT must work even if wake-word detection is disabled.

### Wake-word mode
The target phrase is “Hey Clanker”. Treat this as a custom wake-word requirement. Verify whether the chosen wake-word engine supports training a custom model and document the training/evaluation process. Do not claim a pretrained “Hey Clanker” model exists without evidence.

### Follow-up conversation
After a response, remain in a configurable follow-up listening window. If no speech is detected, return to idle wake-word monitoring.

### Barge-in
While speaking, detect user speech and cancel current output. Provide sensitivity and enable/disable settings to reduce false interruptions.

## 3. Proposed voice pipeline

```text
I2S microphone
  -> audio capture abstraction
  -> wake-word / PTT gate
  -> VAD
  -> STT
  -> conversation orchestrator
  -> response text + emotion
  -> sentence/chunk segmenter
  -> online TTS when available and permitted
       OR local TTS fallback
  -> audio playback queue
  -> I2S output
  -> playback analyzer
  -> mouth movement event
```

## 4. TTS routing

Online TTS is preferred when:
- Internet is available.
- Provider is healthy and within quota.
- User privacy mode permits sending the utterance.
- The selected voice/API is available.

Local TTS is used when:
- Offline.
- Online provider fails or quota is exhausted.
- User chooses privacy/offline mode.
- Online TTS latency is unacceptable.

Keep the provider abstraction independent of a specific vendor.

## 5. Candidate engines

- Online: Google/Gemini TTS candidate; verify current official API, model ID, streaming support, voice design/selection features, free quota and data-use policy.
- Local: Kokoro candidate; benchmark runtime, memory, voice availability and license on Pi 4.
- Lightweight fallback: Piper candidate; verify current maintained distribution, voice quality and individual voice license.

Do not state that two engines produce identical voice identity. The offline voice may sound different. Select the closest acceptable fallback after listening tests.

## 6. Audio format and I2S

Exact microphone, codec, DAC/amplifier, sample rate, bit depth, channel count and GPIO pinout are not yet selected. The implementation must:
- Make these configurable.
- Separate audio capture/playback drivers from STT/TTS logic.
- Support resampling where needed.
- Avoid hard-coded hardware pins in application logic.
- Include a loopback/audio-device diagnostic.
- Document measured CPU and memory use.

## 7. Mouth synchronization

Mouth movement must follow actual played audio, not generated text alone.

A simple first implementation can calculate RMS amplitude over short playback windows, smooth the envelope and publish normalized mouth-open values. Calibrate movement limits only after the actual mechanism is supplied.

Do not implement servo angles in this milestone. Publish a normalized signal or semantic `speaking_level` event to the device abstraction.

## 8. Privacy

- Do not retain raw microphone audio by default.
- Provide a visible/clear listening state and a microphone disable option.
- Do not send audio or transcript to cloud providers without the configured privacy policy.
- Avoid sending retrieved personal memory to cloud TTS/LLM unless explicitly allowed and necessary.
