"""Audio playback queue with turn-correlated cancellation and RMS mouth-sync analyzer."""

import asyncio
import logging

from clanker_core.audio.backends import AudioPlaybackBackend
from clanker_core.audio.effects import RobotVoiceEffect
from clanker_core.audio.models import AudioChunk
from clanker_core.audio.vad import compute_rms_normalized
from clanker_core.bus.event_bus import Event, EventBus

logger = logging.getLogger(__name__)


class PlaybackAnalyzer:
    """Computes smoothed RMS amplitude from played audio and emits playback.level."""

    def __init__(
        self,
        event_bus: EventBus | None = None,
        smoothing: float = 0.4,
        gain: float = 1.0,
    ) -> None:
        self._bus = event_bus
        self._smoothing = smoothing
        self._gain = gain
        self._last_level = 0.0

    def analyze_chunk(self, pcm16: bytes) -> float:
        """Return smoothed normalized RMS amplitude in [0.0, 1.0]."""
        raw = min(1.0, compute_rms_normalized(pcm16) * self._gain)
        smoothed = self._smoothing * raw + (1.0 - self._smoothing) * self._last_level
        self._last_level = round(min(1.0, max(0.0, smoothed)), 4)
        return self._last_level

    async def publish_level(self, turn_id: str, pcm16: bytes) -> float:
        """Analyze *pcm16* and publish a playback.level event."""
        level = self.analyze_chunk(pcm16)
        if self._bus is not None:
            await self._bus.publish(
                Event(
                    name="playback.level",
                    turn_id=turn_id,
                    payload={"level": level},
                )
            )
        return level

    def reset(self) -> None:
        self._last_level = 0.0


class AudioPlaybackQueue:
    """Bounded playback queue supporting barge-in cancellation by turn_id."""

    def __init__(
        self,
        backend: AudioPlaybackBackend,
        event_bus: EventBus | None = None,
        analyzer: PlaybackAnalyzer | None = None,
        effect: RobotVoiceEffect | None = None,
        maxsize: int = 64,
    ) -> None:
        self._backend = backend
        self._bus = event_bus
        self._analyzer = analyzer or PlaybackAnalyzer(event_bus=event_bus)
        self._effect = effect
        self._queue: asyncio.Queue[AudioChunk] = asyncio.Queue(maxsize=maxsize)
        self._cancelled_turns: set[str] = set()
        self._active_turn_id: str | None = None
        self._worker_task: asyncio.Task[None] | None = None
        self._running = False

    async def start(self) -> None:
        """Start the playback backend and consumer worker."""
        if self._running:
            return
        await self._backend.start()
        self._running = True
        self._worker_task = asyncio.create_task(self._consume())

    async def stop(self) -> None:
        """Stop the consumer worker and playback backend."""
        self._running = False
        if self._worker_task is not None:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None
        await self._backend.stop()

    async def enqueue(self, chunk: AudioChunk) -> None:
        """Enqueue *chunk* unless its turn has already been cancelled."""
        if chunk.turn_id in self._cancelled_turns:
            return
        await self._queue.put(chunk)

    async def cancel_turn(self, turn_id: str) -> None:
        """Immediately drop queued chunks for *turn_id* and flush audio output."""
        self._cancelled_turns.add(turn_id)
        if len(self._cancelled_turns) > 100:
            self._cancelled_turns = {turn_id}

        # Drain stale items from queue
        kept: list[AudioChunk] = []
        while not self._queue.empty():
            try:
                item = self._queue.get_nowait()
                if item.turn_id != turn_id:
                    kept.append(item)
                self._queue.task_done()
            except asyncio.QueueEmpty:
                break
        for item in kept:
            await self._queue.put(item)

        if self._active_turn_id == turn_id:
            await self._backend.flush()
            self._analyzer.reset()
            if self._effect is not None:
                self._effect.reset()
            self._active_turn_id = None

        if self._bus is not None:
            await self._bus.publish(
                Event(name="playback.interrupted", turn_id=turn_id)
            )

    async def _consume(self) -> None:
        while self._running:
            chunk = await self._queue.get()
            try:
                if chunk.turn_id in self._cancelled_turns:
                    continue
                if self._active_turn_id != chunk.turn_id:
                    self._active_turn_id = chunk.turn_id
                    if self._bus is not None:
                        await self._bus.publish(
                            Event(name="playback.started", turn_id=chunk.turn_id)
                        )
                if chunk.payload:
                    audio_out = (
                        self._effect.process(chunk.payload, chunk.sample_rate)
                        if self._effect is not None
                        else chunk.payload
                    )
                    # Stream in ~30ms sub-frames for tight mouth-sync timing
                    sub_bytes = max(2, int(chunk.sample_rate * 0.03) * 2)
                    for offset in range(0, len(audio_out), sub_bytes):
                        if chunk.turn_id in self._cancelled_turns:
                            break
                        sub = audio_out[offset : offset + sub_bytes]
                        await self._analyzer.publish_level(chunk.turn_id, sub)
                        await self._backend.play_chunk(sub, chunk.sample_rate)
                if chunk.is_final:
                    self._analyzer.reset()
                    await self._backend.stop()
                    if self._bus is not None:
                        await self._bus.publish(
                            Event(
                                name="playback.level",
                                turn_id=chunk.turn_id,
                                payload={"level": 0.0},
                            )
                        )
                    if self._effect is not None:
                        self._effect.reset()
                    if self._active_turn_id == chunk.turn_id:
                        self._active_turn_id = None
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error playing audio chunk for turn %s", chunk.turn_id)
            finally:
                self._queue.task_done()
