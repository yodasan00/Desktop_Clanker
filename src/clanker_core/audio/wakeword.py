"""Wake-word detection interface, openWakeWord wrapper, and FAR/FRR benchmark helper."""

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class WakeWordDetector(Protocol):
    """Protocol for wake-word detection on 16 kHz mono PCM16 frames."""

    keyword: str

    def process_frame(self, frame_pcm16: bytes) -> float:
        """Return detection confidence in [0.0, 1.0]."""
        ...

    def reset(self) -> None: ...


class OpenWakeWordDetector:
    """openWakeWord adapter for a custom wake-word model (e.g., 'Hey Clanker')."""

    def __init__(
        self,
        model_path: str,
        keyword: str = "hey_clanker",
    ) -> None:
        self.keyword = keyword
        self._model_path = model_path
        self._oww: Any | None = None

    def _load(self) -> Any:
        if self._oww is not None:
            return self._oww
        try:
            from openwakeword.model import Model
        except ImportError as exc:
            raise RuntimeError(
                "openwakeword is not installed. Install with `pip install .[voice]`."
            ) from exc
        self._oww = Model(wakeword_models=[self._model_path])
        return self._oww

    def process_frame(self, frame_pcm16: bytes) -> float:
        import numpy as np

        model = self._load()
        audio = np.frombuffer(frame_pcm16, dtype=np.int16)
        preds = model.predict(audio)
        if not preds:
            return 0.0
        return float(max(preds.values()))

    def reset(self) -> None:
        if self._oww is not None:
            self._oww.reset()


@dataclass(frozen=True)
class WakeWordMetrics:
    """Measured False Accept Rate (FAR) and False Reject Rate (FRR)."""

    total_positives: int
    total_negatives: int
    false_accepts: int
    false_rejects: int

    @property
    def far(self) -> float:
        return self.false_accepts / self.total_negatives if self.total_negatives else 0.0

    @property
    def frr(self) -> float:
        return self.false_rejects / self.total_positives if self.total_positives else 0.0


def evaluate_wakeword_metrics(
    detector: WakeWordDetector,
    positive_clips: list[list[bytes]],
    negative_clips: list[list[bytes]],
    threshold: float = 0.5,
) -> WakeWordMetrics:
    """Measure FAR and FRR across positive ('Hey Clanker') and negative audio clips."""
    false_rejects = 0
    for clip in positive_clips:
        detector.reset()
        triggered = any(detector.process_frame(frame) >= threshold for frame in clip)
        if not triggered:
            false_rejects += 1

    false_accepts = 0
    for clip in negative_clips:
        detector.reset()
        triggered = any(detector.process_frame(frame) >= threshold for frame in clip)
        if triggered:
            false_accepts += 1

    return WakeWordMetrics(
        total_positives=len(positive_clips),
        total_negatives=len(negative_clips),
        false_accepts=false_accepts,
        false_rejects=false_rejects,
    )
