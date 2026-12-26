"""Interactive Push-to-Talk & Hands-Free voice CLI for Clanker."""

import argparse
import asyncio
import logging

from clanker_core.audio.backends import (
    SoundDeviceCaptureBackend,
    SoundDevicePlaybackBackend,
)
from clanker_core.audio.effects import RobotVoiceEffect
from clanker_core.audio.models import AudioSource, InteractionState
from clanker_core.audio.pipeline import VoicePipeline
from clanker_core.audio.playback import AudioPlaybackQueue, PlaybackAnalyzer
from clanker_core.audio.vad import (
    EnergyVAD,
    VADEndpointDetector,
    compute_rms_normalized,
)
from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.cli import build_default_skills, build_orchestrator
from clanker_core.config.logging import configure_logging
from clanker_core.config.settings import ClankerSettings
from clanker_core.device.behaviour import BehaviourEngine
from clanker_core.device.gateway import DeviceGateway
from clanker_core.device.transport import (
    DeviceTransport,
    SerialDeviceTransport,
    SimulatedDeviceTransport,
    WebSocketDeviceTransport,
)
from clanker_core.memory.sqlite_repo import SQLiteMemoryRepository
from clanker_core.providers.stt import WhisperCppSTTProvider
from clanker_core.providers.tts import (
    KokoroTTSProvider,
    LocalTTSRouter,
    PiperTTSProvider,
    TTSProvider,
)
from clanker_core.skills.music import MusicPlayer

logger = logging.getLogger(__name__)


def build_voice_pipeline(
    settings: ClankerSettings,
    memory_repo: SQLiteMemoryRepository | None = None,
    music_player: MusicPlayer | None = None,
) -> tuple[VoicePipeline, AudioPlaybackQueue, SoundDeviceCaptureBackend]:
    """Construct the VoicePipeline from *settings* with skills & music support."""
    bus = EventBus()
    skills, player = build_default_skills(
        bus, music_player=music_player, settings=settings
    )
    orchestrator, _router = build_orchestrator(
        settings, memory_repo=memory_repo, skill_registry=skills
    )

    capture = SoundDeviceCaptureBackend(
        sample_rate=settings.audio_input_sample_rate,
        channels=settings.audio_channels,
        frame_ms=settings.audio_frame_ms,
        device=settings.audio_input_device,
    )
    playback_backend = SoundDevicePlaybackBackend(
        sample_rate=settings.audio_output_sample_rate,
        channels=settings.audio_channels,
        device=settings.audio_output_device,
    )
    effect = RobotVoiceEffect(
        enabled=settings.robot_voice_enabled,
        mix=settings.robot_voice_mix,
    )
    playback_queue = AudioPlaybackQueue(
        backend=playback_backend,
        event_bus=bus,
        analyzer=PlaybackAnalyzer(event_bus=bus, smoothing=0.65, gain=3.0),
        effect=effect,
    )

    stt = WhisperCppSTTProvider(
        whisper_bin=settings.whisper_cpp_bin,
        model_path=settings.whisper_model_path,
    )

    piper = PiperTTSProvider(
        piper_bin=settings.piper_bin,
        model_path=settings.piper_model_path,
        sample_rate=settings.audio_output_sample_rate,
        length_scale=settings.piper_length_scale,
    )
    kokoro = KokoroTTSProvider(
        model_path=settings.kokoro_model_path,
        voices_path=settings.kokoro_voices_path,
        voice=settings.kokoro_voice,
    )
    tts_providers: list[TTSProvider] = (
        [kokoro, piper] if settings.tts_primary == "kokoro" else [piper, kokoro]
    )

    pipeline = VoicePipeline(
        orchestrator=orchestrator,
        stt=stt,
        tts=LocalTTSRouter(tts_providers),
        playback=playback_queue,
        vad=EnergyVAD(threshold=0.003),
        event_bus=bus,
        barge_in_enabled=settings.barge_in_enabled,
        sample_rate=settings.audio_input_sample_rate,
    )
    return pipeline, playback_queue, capture


def build_device_gateway(
    settings: ClankerSettings, event_bus: EventBus
) -> DeviceGateway:
    """Construct DeviceGateway from *settings* (simulated, serial, or websocket)."""
    transport: DeviceTransport
    if settings.device_transport == "serial" and settings.device_serial_port:
        transport = SerialDeviceTransport(
            port=settings.device_serial_port,
            baudrate=settings.device_serial_baud,
        )
    elif settings.device_transport == "websocket":
        transport = WebSocketDeviceTransport(url=settings.device_ws_url)
    else:
        transport = SimulatedDeviceTransport()
    return DeviceGateway(
        transport=transport,
        event_bus=event_bus,
        reconnect_max_s=settings.device_reconnect_max_s,
    )


async def _record_until_enter(capture: SoundDeviceCaptureBackend) -> list[bytes]:
    """Capture audio frames until the user presses Enter."""
    # Drain any stale frames buffered before the user pressed Enter
    while not capture._queue.empty():
        try:
            capture._queue.get_nowait()
        except asyncio.QueueEmpty:
            break

    frames: list[bytes] = []
    stop_event = asyncio.Event()

    async def _collect() -> None:
        async for frame in capture.frames():
            frames.append(frame)
            if stop_event.is_set():
                break

    collector = asyncio.create_task(_collect())
    await asyncio.to_thread(input, "Recording... speak now, then press Enter to stop.")
    stop_event.set()
    collector.cancel()
    try:
        await collector
    except asyncio.CancelledError:
        pass
    return frames


async def _run_turn_with_music_ducking(
    pipeline: VoicePipeline,
    frames: list[bytes],
    source: AudioSource,
    music_player: MusicPlayer,
) -> None:
    was_playing = music_player.is_playing
    if was_playing:
        music_player.set_paused(True)
    try:
        reply = await pipeline.process_utterance(frames, source=source)
        if reply:
            print(f"Clanker> {reply}")
        else:
            print("[No speech detected or empty reply]")
    except Exception as exc:
        print(f"[Voice error: {exc}]")
    finally:
        if was_playing and music_player.is_playing:
            music_player.set_paused(False)


async def run_hands_free_loop(
    pipeline: VoicePipeline,
    capture: SoundDeviceCaptureBackend,
    music_player: MusicPlayer,
    sample_rate: int,
) -> None:
    """Continuously listen using VAD endpointing with self-echo guard."""
    detector = VADEndpointDetector(vad=EnergyVAD(threshold=0.01), sample_rate=sample_rate)
    print("Hands-Free VAD mode active. Speak anytime (Ctrl+C to exit).")
    async for frame in capture.frames():
        if pipeline.state == InteractionState.SPEAKING:
            continue
        utterance = detector.process_frame(frame)
        if utterance:
            await _run_turn_with_music_ducking(
                pipeline, utterance, AudioSource.WAKE_WORD, music_player
            )
            # Drain frames captured while Clanker was speaking to avoid self-echo
            while not capture._queue.empty():
                try:
                    capture._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            detector.reset()


async def run_ptt_loop(settings: ClankerSettings, hands_free: bool = False) -> None:
    """Interactive terminal Push-to-Talk (or Hands-Free VAD) loop."""
    secrets: list[str] = []
    if settings.has_gemini_key() and settings.gemini_api_key is not None:
        secrets.append(settings.gemini_api_key.get_secret_value())
    if settings.has_openrouter_key() and settings.openrouter_api_key is not None:
        secrets.append(settings.openrouter_api_key.get_secret_value())
    configure_logging(level=settings.log_level, explicit_secrets=secrets)

    memory_repo = SQLiteMemoryRepository(settings.memory_db_path)
    music_player = MusicPlayer(
        ytdlp_bin=settings.ytdlp_bin,
        mpv_bin=settings.mpv_bin,
    )
    pipeline, playback_queue, capture = build_voice_pipeline(
        settings, memory_repo=memory_repo, music_player=music_player
    )
    _behaviour = BehaviourEngine(event_bus=pipeline._bus)
    gateway = build_device_gateway(settings, pipeline._bus)

    async def _on_transcribed(event: Event) -> None:
        heard = event.payload.get("text", "")
        print(f"You (heard)> {heard}" if heard else "[Whisper returned empty text]")

    async def _on_skill(event: Event) -> None:
        skill = event.payload.get("skill", "")
        status = event.payload.get("status", "")
        print(f"[Skill] {skill} -> {status}")

    pipeline._bus.subscribe("speech.transcribed", _on_transcribed)
    pipeline._bus.subscribe("skill.started", _on_skill)
    pipeline._bus.subscribe("skill.completed", _on_skill)
    pipeline._bus.subscribe("skill.failed", _on_skill)

    await gateway.connect(max_attempts=1)
    await playback_queue.start()
    await capture.start()
    mode_label = "Hands-Free VAD" if hands_free else "Push-to-Talk"
    print(f"Clanker Voice ({mode_label}) | device={settings.device_transport} connected={gateway.is_connected}")

    try:
        if hands_free:
            await run_hands_free_loop(
                pipeline, capture, music_player, settings.audio_input_sample_rate
            )
            return

        print("Press Enter to talk, type /quit to exit.")
        while True:
            cmd = await asyncio.to_thread(input, "\n[Press Enter to talk, or /quit] ")
            if cmd.strip() in ("/quit", "/exit"):
                break
            was_playing = music_player.is_playing
            if was_playing:
                music_player.set_paused(True)
            frames = await _record_until_enter(capture)
            if not frames:
                print("[No audio captured from microphone]")
                if was_playing and music_player.is_playing:
                    music_player.set_paused(False)
                continue
            peak = max(compute_rms_normalized(f) for f in frames)
            dur = len(b"".join(frames)) / (2 * settings.audio_input_sample_rate)
            print(f"[Captured {dur:.1f}s, peak_rms={peak:.4f}]")
            await _run_turn_with_music_ducking(
                pipeline, frames, AudioSource.PUSH_TO_TALK, music_player
            )
            if was_playing and music_player.is_playing:
                music_player.set_paused(False)
    finally:
        await music_player.stop()
        await capture.stop()
        await playback_queue.stop()
        await gateway.disconnect()
        memory_repo.close()


def main() -> None:
    """Voice CLI entrypoint."""
    parser = argparse.ArgumentParser(description="Clanker Voice CLI")
    parser.add_argument(
        "--hands-free",
        action="store_true",
        help="Use continuous VAD listening instead of Push-to-Talk",
    )
    args = parser.parse_args()
    settings = ClankerSettings()
    asyncio.run(run_ptt_loop(settings, hands_free=args.hands_free))


if __name__ == "__main__":
    main()
