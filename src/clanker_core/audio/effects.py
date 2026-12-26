"""Lightweight, zero-dependency PCM16 audio effects for Clanker's character voice."""

import array
import math


class RobotVoiceEffect:
    """Applies subtle metallic comb resonance and ring modulation to PCM16 audio."""

    def __init__(
        self,
        enabled: bool = True,
        mix: float = 0.65,
        delay_ms: float = 11.0,
        feedback: float = 0.45,
        ring_hz: float = 62.0,
        ring_depth: float = 0.32,
    ) -> None:
        self._enabled = enabled
        self._mix = max(0.0, min(1.0, mix))
        self._delay_ms = max(1.0, delay_ms)
        self._feedback = max(0.0, min(0.7, feedback))
        self._ring_hz = ring_hz
        self._ring_depth = max(0.0, min(0.5, ring_depth))
        self._phase = 0.0
        self._delay_buf: list[float] = []
        self._delay_idx = 0
        self._buf_rate = 0

    def reset(self) -> None:
        """Clear delay buffer and oscillator phase between turns."""
        self._phase = 0.0
        self._delay_buf = []
        self._delay_idx = 0
        self._buf_rate = 0

    def process(self, pcm16: bytes, sample_rate: int = 22050) -> bytes:
        """Return processed 16-bit signed PCM bytes."""
        if not self._enabled or self._mix <= 0.0 or len(pcm16) < 2:
            return pcm16

        delay_samples = max(1, int(sample_rate * self._delay_ms / 1000.0))
        if self._buf_rate != sample_rate or len(self._delay_buf) != delay_samples:
            self._delay_buf = [0.0] * delay_samples
            self._delay_idx = 0
            self._buf_rate = sample_rate

        samples = array.array("h")
        samples.frombytes(pcm16)
        out = array.array("h")

        phase_step = (2.0 * math.pi * self._ring_hz) / float(sample_rate)
        dry_gain = 1.0 - self._mix
        wet_gain = self._mix
        buf = self._delay_buf
        idx = self._delay_idx

        for s in samples:
            dry = float(s)
            delayed = buf[idx]
            comb = dry + self._feedback * delayed
            buf[idx] = comb
            idx = (idx + 1) % delay_samples

            mod = (1.0 - self._ring_depth) + self._ring_depth * math.sin(self._phase)
            self._phase += phase_step
            if self._phase >= 2.0 * math.pi:
                self._phase -= 2.0 * math.pi

            wet = comb * mod
            mixed = int(dry * dry_gain + wet * wet_gain)
            out.append(max(-32768, min(32767, mixed)))

        self._delay_idx = idx
        return out.tobytes()
