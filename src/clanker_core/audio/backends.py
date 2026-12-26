"""Hardware-agnostic audio capture/playback backends and PCM16 resampling."""

import array
import asyncio
from collections.abc import AsyncIterator
import logging
from typing import Any, Protocol, runtime_checkable

from clanker_core.audio.models import AudioFormat

logger = logging.getLogger(__name__)


@runtime_checkable
class AudioCaptureBackend(Protocol):
    """Protocol for capturing raw PCM16 frames from a microphone."""

    format: AudioFormat

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    def frames(self) -> AsyncIterator[bytes]: ...


@runtime_checkable
class AudioPlaybackBackend(Protocol):
    """Protocol for playing PCM16 audio chunks to a speaker/DAC."""

    format: AudioFormat

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def play_chunk(self, pcm16: bytes, sample_rate: int) -> None: ...

    async def flush(self) -> None: ...


def resample_pcm16(
    pcm16: bytes,
    src_rate: int,
    dst_rate: int,
    channels: int = 1,
) -> bytes:
    """Resample 16-bit signed PCM audio to mono at *dst_rate* using linear interpolation."""
    if not pcm16:
        return b""
    samples = array.array("h")
    samples.frombytes(pcm16)

    # Downmix to mono if multi-channel
    if channels > 1:
        mono = array.array("h")
        for i in range(0, len(samples) - (channels - 1), channels):
            avg = sum(samples[i : i + channels]) // channels
            mono.append(avg)
        samples = mono

    if src_rate == dst_rate or len(samples) < 2:
        return samples.tobytes()

    ratio = src_rate / dst_rate
    out_len = max(1, int(round(len(samples) / ratio)))
    out = array.array("h")
    max_idx = len(samples) - 1

    for i in range(out_len):
        pos = i * ratio
        idx = int(pos)
        if idx >= max_idx:
            out.append(samples[max_idx])
        else:
            frac = pos - idx
            val = int(samples[idx] * (1.0 - frac) + samples[idx + 1] * frac)
            out.append(max(-32768, min(32767, val)))
    return out.tobytes()


class SoundDeviceCaptureBackend:
    """Microphone capture using sounddevice (lazy-imported)."""

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        frame_ms: int = 30,
        device: str | int | None = None,
    ) -> None:
        self.format = AudioFormat(sample_rate=sample_rate, channels=channels)
        self._frame_samples = int(sample_rate * frame_ms / 1000)
        self._device = device
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=100)
        self._stream: Any | None = None
        self._running = False

    async def start(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "sounddevice is not installed. Install with `pip install .[audio]`."
            ) from exc

        loop = asyncio.get_running_loop()

        def _callback(indata: Any, _frames: int, _time: Any, status: Any) -> None:
            if status:
                logger.debug("Audio capture status: %s", status)
            data = bytes(indata)
            loop.call_soon_threadsafe(self._enqueue_drop_oldest, data)

        self._stream = sd.RawInputStream(
            samplerate=self.format.sample_rate,
            channels=self.format.channels,
            dtype="int16",
            blocksize=self._frame_samples,
            device=self._device,
            callback=_callback,
        )
        self._stream.start()
        self._running = True

    def _enqueue_drop_oldest(self, data: bytes) -> None:
        if self._queue.full():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        self._queue.put_nowait(data)

    async def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    async def frames(self) -> AsyncIterator[bytes]:
        while self._running:
            chunk = await self._queue.get()
            yield chunk


class SoundDevicePlaybackBackend:
    """Speaker/DAC playback using sounddevice (lazy-imported)."""

    def __init__(
        self,
        sample_rate: int = 22050,
        channels: int = 1,
        device: str | int | None = None,
    ) -> None:
        self.format = AudioFormat(sample_rate=sample_rate, channels=channels)
        self._device = device
        self._stream: Any | None = None

    async def start(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "sounddevice is not installed. Install with `pip install .[audio]`."
            ) from exc

        self._stream = sd.RawOutputStream(
            samplerate=self.format.sample_rate,
            channels=self.format.channels,
            dtype="int16",
            device=self._device,
        )
        self._stream.start()

    async def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    async def play_chunk(self, pcm16: bytes, sample_rate: int) -> None:
        if not pcm16:
            return
        if self._stream is None:
            await self.start()
        if self._stream is None:
            return
        data = (
            resample_pcm16(pcm16, sample_rate, self.format.sample_rate)
            if sample_rate != self.format.sample_rate
            else pcm16
        )
        await asyncio.to_thread(self._stream.write, data)

    async def flush(self) -> None:
        if self._stream is not None:
            await asyncio.to_thread(self._stream.stop)
            await asyncio.to_thread(self._stream.start)
