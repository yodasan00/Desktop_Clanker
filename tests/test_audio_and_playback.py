"""Tests for PCM16 resampling, EnergyVAD, WakeWordMetrics, PlaybackAnalyzer, and AudioPlaybackQueue."""

import array
import asyncio

from clanker_core.audio.backends import resample_pcm16
from clanker_core.audio.effects import RobotVoiceEffect
from clanker_core.audio.models import AudioChunk, AudioFormat
from clanker_core.audio.playback import AudioPlaybackQueue, PlaybackAnalyzer
from clanker_core.audio.vad import EnergyVAD, VADEndpointDetector
from clanker_core.audio.wakeword import evaluate_wakeword_metrics
from clanker_core.bus.event_bus import Event, EventBus


def _make_pcm(samples: list[int]) -> bytes:
    return array.array("h", samples).tobytes()


class _FakePlaybackBackend:
    def __init__(self) -> None:
        self.format = AudioFormat(sample_rate=22050, channels=1)
        self.played: list[bytes] = []
        self.flushed = 0

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def play_chunk(self, pcm16: bytes, sample_rate: int) -> None:
        _ = sample_rate
        self.played.append(pcm16)

    async def flush(self) -> None:
        self.flushed += 1


def test_resample_pcm16_downsamples_and_downmixes() -> None:
    stereo_24k = _make_pcm([1000, -1000] * 240)  # cancels to 0 in mono
    mono_16k = resample_pcm16(stereo_24k, src_rate=24000, dst_rate=16000, channels=2)
    out_samples = array.array("h")
    out_samples.frombytes(mono_16k)
    assert len(out_samples) == 160
    assert all(s == 0 for s in out_samples)


def test_energy_vad_detects_speech_vs_silence() -> None:
    vad = EnergyVAD(threshold=0.05)
    silence = _make_pcm([0] * 160)
    speech = _make_pcm([8000, -8000] * 80)
    assert vad.is_speech(silence) is False
    assert vad.is_speech(speech) is True


async def test_playback_queue_plays_and_cancels_stale_turn() -> None:
    backend = _FakePlaybackBackend()
    bus = EventBus()
    events: list[str] = []

    async def on_ev(ev: Event) -> None:
        events.append(ev.name)

    bus.subscribe("*", on_ev)
    queue = AudioPlaybackQueue(backend=backend, event_bus=bus)
    await queue.start()

    try:
        # Cancel turn-1 before its chunk is played
        await queue.cancel_turn("turn-1")
        await queue.enqueue(AudioChunk(request_id="r1", turn_id="turn-1", payload=_make_pcm([5000] * 40)))
        await queue.enqueue(AudioChunk(request_id="r2", turn_id="turn-2", payload=_make_pcm([6000] * 40), is_final=True))
        await asyncio.sleep(0.05)

        assert len(backend.played) == 1
        assert backend.played[0] == _make_pcm([6000] * 40)
        assert "playback.interrupted" in events
        assert "playback.level" in events
    finally:
        await queue.stop()


def test_playback_analyzer_smooths_rms() -> None:
    analyzer = PlaybackAnalyzer(smoothing=0.5)
    lvl1 = analyzer.analyze_chunk(_make_pcm([16384] * 100))
    lvl2 = analyzer.analyze_chunk(_make_pcm([0] * 100))
    assert 0.2 <= lvl1 <= 0.3
    assert lvl2 < lvl1


class _StubWakeWord:
    keyword = "hey_clanker"

    def process_frame(self, frame_pcm16: bytes) -> float:
        return 0.9 if frame_pcm16 == b"WAKE" else 0.1

    def reset(self) -> None:
        pass


def test_evaluate_wakeword_metrics_far_and_frr() -> None:
    metrics = evaluate_wakeword_metrics(
        detector=_StubWakeWord(),
        positive_clips=[[b"noise", b"WAKE"], [b"noise", b"noise"]],
        negative_clips=[[b"noise"], [b"WAKE"]],
        threshold=0.5,
    )
    assert metrics.frr == 0.5
    assert metrics.far == 0.5


def test_robot_voice_effect_bypass_and_process() -> None:
    dry = _make_pcm([2000, -2000] * 200)
    bypass = RobotVoiceEffect(enabled=False)
    assert bypass.process(dry, sample_rate=22050) == dry

    robot = RobotVoiceEffect(enabled=True, mix=0.35)
    wet = robot.process(dry, sample_rate=22050)
    assert len(wet) == len(dry)
    assert wet != dry


def test_vad_endpoint_detector_captures_utterance() -> None:
    detector = VADEndpointDetector(
        vad=EnergyVAD(threshold=0.05),
        pre_roll_frames=2,
        min_speech_frames=2,
        end_silence_frames=3,
    )
    silence = _make_pcm([0] * 160)
    speech = _make_pcm([8000, -8000] * 80)

    assert detector.process_frame(silence) is None
    assert detector.process_frame(speech) is None
    assert detector.process_frame(speech) is None  # speech started with 2 pre-roll frames
    assert detector.process_frame(silence) is None
    assert detector.process_frame(silence) is None
    utterance = detector.process_frame(silence)
    assert utterance is not None
    assert len(utterance) == 5  # 2 speech (pre-roll) + 3 trailing silence

    assert detector.process_frame(speech) is None
    detector.reset()
    assert detector.process_frame(silence) is None
