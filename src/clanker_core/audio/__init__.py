"""Audio I/O, VAD, wake-word, playback queue, and voice pipeline."""

from clanker_core.audio.backends import (
    AudioCaptureBackend,
    AudioPlaybackBackend,
    SoundDeviceCaptureBackend,
    SoundDevicePlaybackBackend,
    resample_pcm16,
)
from clanker_core.audio.effects import RobotVoiceEffect
from clanker_core.audio.gpio_controls import PiGPIOController
from clanker_core.audio.models import (
    AudioChunk,
    AudioFormat,
    AudioSource,
    InteractionState,
    Transcript,
    TTSRequest,
)
from clanker_core.audio.pipeline import VoicePipeline
from clanker_core.audio.playback import AudioPlaybackQueue, PlaybackAnalyzer
from clanker_core.audio.vad import EnergyVAD, SileroVAD, VADProvider, compute_rms_normalized
from clanker_core.audio.wakeword import (
    OpenWakeWordDetector,
    WakeWordDetector,
    WakeWordMetrics,
    evaluate_wakeword_metrics,
)

__all__ = [
    "AudioCaptureBackend",
    "AudioChunk",
    "AudioFormat",
    "AudioPlaybackBackend",
    "AudioPlaybackQueue",
    "AudioSource",
    "EnergyVAD",
    "InteractionState",
    "OpenWakeWordDetector",
    "PiGPIOController",
    "PlaybackAnalyzer",
    "RobotVoiceEffect",
    "SileroVAD",
    "SoundDeviceCaptureBackend",
    "SoundDevicePlaybackBackend",
    "TTSRequest",
    "Transcript",
    "VADProvider",
    "VoicePipeline",
    "WakeWordDetector",
    "WakeWordMetrics",
    "compute_rms_normalized",
    "evaluate_wakeword_metrics",
    "resample_pcm16",
]
