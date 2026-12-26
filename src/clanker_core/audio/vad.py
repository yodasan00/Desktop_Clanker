"""Voice Activity Detection (VAD) interfaces, endpointing, and implementations."""

import array
from collections import deque
import math
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class VADProvider(Protocol):
    """Protocol for detecting speech in a 16 kHz mono PCM16 frame."""

    def is_speech(self, frame_pcm16: bytes, sample_rate: int = 16000) -> bool: ...


def compute_rms_normalized(pcm16: bytes) -> float:
    """Return normalized RMS amplitude in [0.0, 1.0] for 16-bit signed PCM."""
    if len(pcm16) < 2:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm16)
    if not samples:
        return 0.0
    mean_sq = sum(s * s for s in samples) / len(samples)
    rms = math.sqrt(mean_sq) / 32768.0
    return min(1.0, max(0.0, rms))


class EnergyVAD:
    """Zero-dependency RMS energy VAD for tests and lightweight fallback."""

    def __init__(self, threshold: float = 0.02) -> None:
        self._threshold = threshold

    def is_speech(self, frame_pcm16: bytes, sample_rate: int = 16000) -> bool:
        _ = sample_rate
        return compute_rms_normalized(frame_pcm16) >= self._threshold


class SileroVAD:
    """Silero VAD wrapper (lazy-imports silero_vad and torch/onnx)."""

    def __init__(self, threshold: float = 0.5) -> None:
        self._threshold = threshold
        self._model: Any | None = None

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            from silero_vad import load_silero_vad
        except ImportError as exc:
            raise RuntimeError(
                "silero-vad is not installed. Install with `pip install .[voice]`."
            ) from exc
        self._model = load_silero_vad(onnx=True)
        return self._model

    def is_speech(self, frame_pcm16: bytes, sample_rate: int = 16000) -> bool:
        if len(frame_pcm16) < 2:
            return False
        import numpy as np
        import torch

        model = self._load()
        samples = np.frombuffer(frame_pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        prob = float(model(torch.from_numpy(samples), sample_rate).item())
        return prob >= self._threshold


class VADEndpointDetector:
    """Buffers pre-roll audio and detects speech start/end for hands-free listening."""

    def __init__(
        self,
        vad: VADProvider,
        sample_rate: int = 16000,
        pre_roll_frames: int = 5,
        min_speech_frames: int = 3,
        end_silence_frames: int = 25,
    ) -> None:
        self._vad = vad
        self._sample_rate = sample_rate
        self._pre_roll: deque[bytes] = deque(maxlen=pre_roll_frames)
        self._min_speech = min_speech_frames
        self._end_silence = end_silence_frames
        self._in_speech = False
        self._speech_count = 0
        self._silence_count = 0
        self._utterance: list[bytes] = []

    def process_frame(self, frame_pcm16: bytes) -> list[bytes] | None:
        """Feed one audio frame. Returns complete utterance frames when speech ends."""
        is_sp = self._vad.is_speech(frame_pcm16, self._sample_rate)

        if not self._in_speech:
            self._pre_roll.append(frame_pcm16)
            if is_sp:
                self._speech_count += 1
                if self._speech_count >= self._min_speech:
                    self._in_speech = True
                    self._silence_count = 0
                    self._utterance = list(self._pre_roll)
            else:
                self._speech_count = 0
            return None

        self._utterance.append(frame_pcm16)
        if is_sp:
            self._silence_count = 0
            return None

        self._silence_count += 1
        if self._silence_count >= self._end_silence:
            completed = self._utterance
            self.reset()
            return completed
        return None

    def reset(self) -> None:
        """Clear buffered audio and reset speech state."""
        self._in_speech = False
        self._speech_count = 0
        self._silence_count = 0
        self._utterance = []
        self._pre_roll.clear()
