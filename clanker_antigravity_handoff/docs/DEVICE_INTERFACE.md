# Device Interface and Face Behaviour

## 1. Known hardware

- Production host: Raspberry Pi 4 Model B, 8 GB.
- Controller: ESP32-WROOM-32.
- Face hardware: six servos for eyes and one servo for mouth.
- Eye mechanical reference: MakerWorld “Animatronic Eyes – Compact with Arduino”, model 1217039.
- Mouth is a separate one-servo mechanism/inspiration.
- Exact STL/3MF assembly, servo-to-axis mapping, safe ranges, neutral angles and pinout have not yet been supplied.

## 2. Separation of responsibilities

Raspberry Pi:
- Owns AI, conversation, personality, memory, audio and high-level behaviour.
- Emits semantic expression requests.
- Sends playback-level or normalized mouth signal as appropriate.

ESP32:
- Owns deterministic servo timing and low-level movement.
- Applies calibrated limits and motion smoothing.
- Rejects malformed/out-of-range commands.
- Continues safely or returns to a defined safe state on communication loss.

## 3. Do not assume mechanics

Until the user supplies the mechanical files and servo mapping:
- Do not assign servo channels to axes.
- Do not invent GPIO pins.
- Do not invent pulse widths or angle limits.
- Do not generate final servo motion code.
- Do not infer whether eyes are coupled or independent.

## 4. Semantic command contract

Prefer named presets and bounded parameters, e.g.:

```json
{
  "version": 1,
  "type": "expression",
  "turn_id": "example-turn",
  "preset": "curious",
  "intensity": 0.7,
  "gaze": "user",
  "duration_ms": 900
}
```

For mouth synchronization, send a normalized speaking level or a compact stream of bounded values. ESP32 performs smoothing and local calibration.

## 5. Reliability

- Use acknowledgements/heartbeat if supported by chosen transport.
- Reconnect with bounded backoff.
- Device disconnection must not crash or block the AI.
- Validate every incoming command.
- Apply hard safety limits in firmware.
- Avoid blocking network operations in servo timing loops.
- Keep transport behind a `DeviceTransport` interface; WebSocket is the current candidate, not an irreversible choice.
