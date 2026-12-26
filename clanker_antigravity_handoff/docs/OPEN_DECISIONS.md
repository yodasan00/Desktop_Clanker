# Open Decisions and Assumptions Register

Antigravity must not silently resolve these items by guessing. It should propose options, explain trade-offs and ask the user when the decision materially affects implementation.

| Item | Status | Required next action |
|---|---|---|
| Exact I2S microphone | Selected (`INMP441`) | Wire to Pi 4 I2S (`3.3V`, `GND`, `BCLK=GPIO18`, `WS=GPIO19`, `SD=GPIO20`, `L/R=GND`) |
| I2S output hardware (DAC/amp) | Selected (`SmartElex MAX98357A` + `0.5W 8Ω 36mm speaker`) | Wire to Pi 4 I2S (`5V`, `GND`, `BCLK=GPIO18`, `LRC=GPIO19`, `DIN=GPIO21`); cap output volume for 0.5W speaker |
| Audio sample rate/bit depth | 16 kHz / 48 kHz mono/stereo (software resampled) | Configure ALSA I2S (`googlevoicehat-soundcard` or `hifiberry-dac` + `inmp441` overlay) in M6 |
| GPIO pin assignments | Assigned for I2S (Pi 4) | `GPIO18` (BCLK), `GPIO19` (LRCLK), `GPIO20` (I2S IN), `GPIO21` (I2S OUT); PTT button pin optional |
| Wake-word custom model | Unverified | Test “Hey Clanker” training/support and benchmark |
| Final cloud LLM model ID | Unlocked | Verify current official docs, free tier, data policy |
| Final cloud TTS model/API | Closed (Local-only TTS) | User selected local-only TTS (`Kokoro 82M` / `Piper`); no cloud TTS |
| Local LLM size | Benchmark pending | Test on Pi 4 |
| Kokoro performance on Pi | Benchmark pending | Measure speed/RAM/CPU |
| Piper voice | Not selected | Evaluate voice and license |
| Final voice accent/pitch | Not selected | Listen-test candidate voices |
| Device transport | WebSocket candidate | Confirm after prototype |
| Eye servo axis mapping | Deferred | User will provide model/assembly later |
| Mouth mechanism mapping | Deferred | User will provide model/assembly later |
| Servo limits and calibration | Deferred | Measure actual mechanism |
| Local management UI | Deferred | Decide only if needed |

## Important correction policy

Earlier brainstorming mentioned specific Gemini model labels and free-tier assumptions. Those are not frozen requirements. Verify all model names, product availability, endpoint names, quotas and data terms against current official sources before writing provider adapters. Never assume a cloud service will remain free.
