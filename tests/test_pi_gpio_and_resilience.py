"""Tests for M6 PiGPIOController and offline/device-outage resilience."""

import array
from collections.abc import AsyncIterator

from clanker_core.audio.gpio_controls import PiGPIOController
from clanker_core.audio.models import AudioChunk, AudioFormat, AudioSource, TTSRequest, Transcript
from clanker_core.audio.pipeline import VoicePipeline
from clanker_core.audio.playback import AudioPlaybackQueue
from clanker_core.audio.vad import EnergyVAD
from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.config.settings import PrivacyMode, ProviderPreference
from clanker_core.device.gateway import DeviceGateway
from clanker_core.device.transport import SimulatedDeviceTransport
from clanker_core.orchestrator.conversation import ConversationOrchestrator
from clanker_core.providers.base import (
    LLMEvent,
    LLMEventType,
    LLMRequest,
    ProviderTimeoutError,
    TurnCancellationToken,
)
from clanker_core.providers.router import AIRouter
from clanker_core.providers.tts import LocalTTSRouter


async def test_pi_gpio_controller_ptt_and_mode_switch() -> None:
    bus = EventBus()
    seen: list[tuple[str, dict]] = []

    async def capture(ev: Event) -> None:
        seen.append((ev.name, ev.payload))

    bus.subscribe("*", capture)

    pins = {17: False, 27: False}  # 27 False = PTT mode
    gpio = PiGPIOController(ptt_pin=17, mode_switch_pin=27, event_bus=bus, pin_reader=lambda p: pins[p])
    assert gpio.start() is True

    await gpio.poll()
    assert ("mode.changed", {"mode": "push_to_talk"}) in seen

    pins[17] = True
    pins[27] = True  # 27 True = Wake-Word mode
    await gpio.poll()
    assert ("audio.ptt_pressed", {}) in seen
    assert ("mode.changed", {"mode": "wake_word"}) in seen


class _FailingCloud:
    name = "gemini"
    is_cloud = True

    async def generate(self, _req: LLMRequest, cancel_token: TurnCancellationToken | None = None) -> AsyncIterator[LLMEvent]:
        _ = cancel_token
        raise ProviderTimeoutError("network down")
        yield  # pragma: no cover

    async def health_check(self) -> bool:
        return False


class _OfflineLocal:
    name = "ollama"
    is_cloud = False

    async def generate(self, req: LLMRequest, cancel_token: TurnCancellationToken | None = None) -> AsyncIterator[LLMEvent]:
        _ = cancel_token
        yield LLMEvent(type=LLMEventType.TOKEN, turn_id=req.turn_id, text_delta="Still here offline.", provider_name=self.name)
        yield LLMEvent(type=LLMEventType.COMPLETED, turn_id=req.turn_id, provider_name=self.name)

    async def health_check(self) -> bool:
        return True


class _StubSTT:
    name = "stt"

    async def transcribe(self, _pcm: bytes, sample_rate: int = 16000, source: AudioSource = AudioSource.PUSH_TO_TALK) -> Transcript:
        _ = sample_rate
        return Transcript(text="Hello", source=source)


class _StubTTS:
    name = "tts"

    async def synthesize(self, req: TTSRequest, cancel_token: TurnCancellationToken | None = None):
        _ = cancel_token
        yield AudioChunk(request_id=req.request_id, turn_id=req.turn_id, payload=b"\x01\x02" * 20, is_final=True)


class _FakePlayback:
    def __init__(self) -> None:
        self.format = AudioFormat(sample_rate=22050, channels=1)
        self.played: list[bytes] = []

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def play_chunk(self, pcm16: bytes, _sr: int) -> None:
        self.played.append(pcm16)

    async def flush(self) -> None:
        pass


async def test_survives_cloud_and_device_outage() -> None:
    bus = EventBus()
    router = AIRouter(cloud_provider=_FailingCloud(), local_provider=_OfflineLocal(), preference=ProviderPreference.AUTO)
    orch = ConversationOrchestrator(router=router, event_bus=bus, privacy_mode=PrivacyMode.CLOUD_FILTERED)

    # Device fails to connect, yet conversation & audio still succeed
    gateway = DeviceGateway(transport=SimulatedDeviceTransport(fail_connect=True), event_bus=bus)
    assert await gateway.connect() is False

    playback = AudioPlaybackQueue(backend=_FakePlayback(), event_bus=bus)
    await playback.start()
    try:
        pipeline = VoicePipeline(
            orchestrator=orch,
            stt=_StubSTT(),
            tts=LocalTTSRouter([_StubTTS()]),
            playback=playback,
            vad=EnergyVAD(threshold=0.05),
            event_bus=bus,
        )
        speech = array.array("h", [10000, -10000] * 80).tobytes()
        reply = await pipeline.process_utterance([speech])
        assert reply == "Still here offline."
    finally:
        await playback.stop()
