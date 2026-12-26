"""End-to-end mocked tests for VoicePipeline (PTT, mute, wake-word, barge-in)."""

import array
import asyncio
from collections.abc import AsyncIterator

from clanker_core.audio.models import AudioChunk, AudioFormat, AudioSource, InteractionState, TTSRequest, Transcript
from clanker_core.audio.pipeline import VoicePipeline
from clanker_core.audio.playback import AudioPlaybackQueue
from clanker_core.audio.vad import EnergyVAD
from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.config.settings import PrivacyMode, ProviderPreference
from clanker_core.orchestrator.conversation import ConversationOrchestrator
from clanker_core.providers.base import LLMEvent, LLMEventType, LLMRequest, TurnCancellationToken
from clanker_core.providers.router import AIRouter
from clanker_core.providers.tts import LocalTTSRouter


class _FakeLLM:
    name = "stub"
    is_cloud = False

    async def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        _ = cancel_token
        yield LLMEvent(type=LLMEventType.TOKEN, turn_id=request.turn_id, text_delta="Oh, ", provider_name=self.name)
        yield LLMEvent(type=LLMEventType.TOKEN, turn_id=request.turn_id, text_delta="hello.", provider_name=self.name)
        yield LLMEvent(type=LLMEventType.COMPLETED, turn_id=request.turn_id, provider_name=self.name)

    async def health_check(self) -> bool:
        return True


class _FakeSTT:
    name = "stub_stt"

    async def transcribe(self, audio_pcm16: bytes, sample_rate: int = 16000, source: AudioSource = AudioSource.PUSH_TO_TALK) -> Transcript:
        _ = (audio_pcm16, sample_rate)
        return Transcript(text="Hey Clanker", source=source)


class _FakeTTS:
    name = "stub_tts"

    async def synthesize(self, request: TTSRequest, cancel_token: TurnCancellationToken | None = None):
        _ = cancel_token
        yield AudioChunk(request_id=request.request_id, turn_id=request.turn_id, payload=b"\x00\x40" * 20, is_final=True)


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


class _FakeWakeWord:
    keyword = "hey_clanker"

    def process_frame(self, frame_pcm16: bytes) -> float:
        return 0.95 if frame_pcm16 == b"HEY" else 0.0

    def reset(self) -> None:
        pass


async def test_voice_pipeline_ptt_round_trip_and_mute() -> None:
    bus = EventBus()
    events: list[str] = []

    async def on_ev(ev: Event) -> None:
        events.append(ev.name)

    bus.subscribe("*", on_ev)

    router = AIRouter(local_provider=_FakeLLM(), preference=ProviderPreference.OLLAMA)
    orch = ConversationOrchestrator(router=router, event_bus=bus, privacy_mode=PrivacyMode.STRICT_LOCAL)
    backend = _FakePlaybackBackend()
    playback = AudioPlaybackQueue(backend=backend, event_bus=bus)
    await playback.start()

    try:
        pipeline = VoicePipeline(
            orchestrator=orch,
            stt=_FakeSTT(),
            tts=LocalTTSRouter([_FakeTTS()]),
            playback=playback,
            vad=EnergyVAD(threshold=0.05),
            event_bus=bus,
            wake_word=_FakeWakeWord(),
        )

        # Wake-word detection
        assert await pipeline.process_wake_frame(b"HEY") is True
        assert "audio.wake_detected" in events

        # PTT round-trip
        speech_frame = array.array("h", [10000, -10000] * 80).tobytes()
        reply = await pipeline.process_utterance([speech_frame], source=AudioSource.PUSH_TO_TALK)
        await asyncio.sleep(0.05)

        assert reply == "Oh, hello."
        assert pipeline.state == InteractionState.FOLLOW_UP
        assert len(backend.played) == 1
        assert "speech.transcribed" in events
        assert "tts.chunk_ready" in events

        # Muted mic ignores utterances
        pipeline.muted = True
        assert await pipeline.process_utterance([speech_frame]) == ""
    finally:
        await playback.stop()


def test_build_voice_pipeline_wires_components() -> None:
    from clanker_core.config.settings import ClankerSettings
    from clanker_core.voice_cli import build_voice_pipeline

    settings = ClankerSettings(_env_file=None, tts_primary="piper")
    pipeline, playback, capture = build_voice_pipeline(settings)
    assert pipeline is not None
    assert playback is not None
    assert capture.format.sample_rate == 16000
