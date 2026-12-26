# Clanker

**Clanker** is a standalone, voice-first, sarcastic AI companion with a physical 7-servo animatronic face—prototyped on Windows and designed to run standalone on a **Raspberry Pi 4 (8 GB)** paired with an **ESP32-WROOM-32**.

---

## Features

- **Hybrid AI Routing:** Connects to **Google Gemini** (`gemini-3.5-flash-lite` with `gemini-3.1-flash-lite` fallback), **OpenRouter**, or local **Ollama** (`qwen2.5:1.5b`) with privacy modes (`strict_local`, `cloud_filtered`, `cloud_full`) and circuit-breaker fallback.
- **Personality & Persistent Memory:** Config-driven sarcastic character (`CharacterProfile` + bounded `MoodManager`) backed by **SQLite** with automatic fact extraction, deduplication, `SecretFilter`, and `CloudContextFilter`.
- **Local-Only Voice Pipeline:**
  - **Input:** Push-to-Talk or `--hands-free` VAD (`VADEndpointDetector` with self-echo guard).
  - **STT:** Local `whisper.cpp` (`ggml-small.en-q5_1.bin`) with automatic gain normalization and zero raw audio retention.
  - **TTS:** Local-only **Kokoro 82M** (`am_michael` / `bm_george`) with **Piper** (`en_GB-alan-medium`) fallback and optional `RobotVoiceEffect` DSP.
- **7-Servo Animatronic Face (ESP32-WROOM-32):**
  - **Mouth (`GPIO 13`):** Real-time 30 ms RMS lip-sync with calibrated limits (`95°` closed → `20°` open) and fail-safe close.
  - **Eyes (`GPIO 14, 25, 26, 27, 32, 33`):** Ported 3D `lookAt(x, y, z)` convergence + polynomial linkage compensation from [ManlyMorgan/Animatronic-Eye](https://github.com/ManlyMorgan/Animatronic-Eye), smooth cubic easing, quiet natural blinking, and AI/idle expressions.
- **Schema-Validated Skills:** Built-in `get_current_time`, `set_timer`, and YouTube audio playback (`play_music`, `stop_music`, `set_music_volume` via `yt-dlp` + `mpv` with auto-pause while speaking).

---

## Architecture

```text
Microphone (sounddevice / INMP441 I2S on Pi)
   │
   ▼
VAD / Push-to-Talk ──► whisper.cpp (Local STT)
   │
   ▼
ConversationOrchestrator ◄──► SQLite Memory + SecretFilter
   │                     ◄──► Personality + MoodManager
   │                     ◄──► SkillRegistry (Clock, Timer, Music)
   ▼
AIRouter (Gemini / OpenRouter / Ollama)
   │
   ├──────────────────────────────────┐
   ▼                                  ▼
Local TTS (Kokoro / Piper)     BehaviourEngine
   │                                  │
   ▼                                  ▼
AudioPlaybackQueue +           DeviceGateway (Serial / WebSocket)
PlaybackAnalyzer (30ms RMS) ──────────┼──► ESP32-WROOM-32 (7 Servos)
```

---

## Hardware & Pinout

### ESP32-WROOM-32 (7 Servos — External 5V 2–3A Supply + Shared GND)
| Axis | GPIO |
|---|---|
| Mouth | `GPIO 13` |
| Left Eye L/R (`l_lr`) | `GPIO 14` |
| Left Eye U/D (`l_ud`) | `GPIO 25` |
| Left Eyelid (`l_lid`) | `GPIO 26` |
| Right Eye L/R (`r_lr`) | `GPIO 27` |
| Right Eye U/D (`r_ud`) | `GPIO 32` |
| Right Eyelid (`r_lid`) | `GPIO 33` |

### Raspberry Pi 4 (8 GB)
- **INMP441 I2S Mic:** `GPIO 18` (BCLK), `GPIO 19` (LRCLK), `GPIO 20` (SD), `3.3V`, `GND`, `L/R→GND`
- **MAX98357A I2S Amp + 0.5W 8Ω Speaker:** `GPIO 18` (BCLK), `GPIO 19` (LRC), `GPIO 21` (DIN), `5V`, `GND`
- **Physical Controls (optional):** PTT Button on `GPIO 17 ↔ GND`, PTT/Wake-Word Switch on `GPIO 27 ↔ GND`

---

## Quickstart (Windows PC)

1. **Create virtual environment & install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -e ".[dev,cloud,audio,device,music]"
   .\.venv\Scripts\pip.exe install kokoro-onnx
   ```
2. **Download local STT & TTS models (`models/` is gitignored):**
   ```powershell
   .\.venv\Scripts\python.exe scripts\setup_voice.py
   ```
3. **Install `mpv` (for music skill):**
   ```powershell
   winget install --id shinchiro.mpv -e
   ```
4. **Configure `.env`:**
   Copy `.env.example` to `.env` and fill in your API key(s) and printed model paths. Never commit `.env`.
5. **Flash ESP32 firmware:**
   ```powershell
   & "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d clanker -t upload --upload-port COM4
   ```
6. **Run Clanker:**
   ```powershell
   # Voice mode (Push-to-Talk)
   .\.venv\Scripts\python.exe -m clanker_core.voice_cli

   # Voice mode (Hands-Free VAD)
   .\.venv\Scripts\python.exe -m clanker_core.voice_cli --hands-free

   # Text chat mode
   .\.venv\Scripts\python.exe -m clanker_core.cli
   ```

---

## Raspberry Pi 4 Deployment

1. Flash **Raspberry Pi OS 64-bit (Bookworm)** and clone this repository.
2. Run the automated Pi 4 setup script (builds `whisper.cpp` on ARM64, downloads models, creates `.venv`):
   ```bash
   bash deploy/pi4/install_pi4.sh
   ```
3. Configure I2S audio using [deploy/pi4/config_i2s.txt](deploy/pi4/config_i2s.txt), copy your `.env` (setting `CLANKER_DEVICE_SERIAL_PORT=/dev/ttyUSB0`), and cap speaker volume (`amixer sset Master 45%`) to protect the 0.5W speaker.
4. Run the Pi 4 benchmark harness:
   ```bash
   .venv/bin/python scripts/benchmark_pi4.py
   ```
5. Enable auto-start on boot with [deploy/pi4/clanker.service](deploy/pi4/clanker.service).

---

## Tests

Run the offline unit test suite (57 tests, mocked providers—no live API keys or hardware required):

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Credits

- Eye mechanism & 3D `lookAt` kinematics based on [ManlyMorgan/Animatronic-Eye](https://github.com/ManlyMorgan/Animatronic-Eye) (MakerWorld #1217039).
