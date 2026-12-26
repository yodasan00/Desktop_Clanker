"""Local-only Text-to-Speech (TTS) providers: Piper, Kokoro 82M, and LocalTTSRouter."""

import asyncio
from collections.abc import AsyncIterator
import logging
from typing import Any, Protocol, runtime_checkable

from clanker_core.audio.models import AudioChunk, TTSRequest
from clanker_core.providers.base import TurnCancellationToken

logger = logging.getLogger(__name__)


@runtime_checkable
class TTSProvider(Protocol):
    """Protocol for synthesizing speech audio chunks locally."""

    name: str

    def synthesize(
        self,
        request: TTSRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[AudioChunk]: ...


class PiperTTSProvider:
    """Local Piper TTS adapter streaming raw PCM16 via piper CLI."""

    name = "piper"

    def __init__(
        self,
        piper_bin: str = "piper",
        model_path: str | None = None,
        sample_rate: int = 22050,
        chunk_bytes: int = 4096,
        length_scale: float = 1.05,
    ) -> None:
        self._bin = piper_bin
        self._model_path = model_path
        self._sample_rate = sample_rate
        self._chunk_bytes = chunk_bytes
        self._length_scale = max(0.5, min(2.0, length_scale))

    async def synthesize(
        self,
        request: TTSRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[AudioChunk]:
        if not self._model_path:
            raise RuntimeError("CLANKER_PIPER_MODEL_PATH is not configured.")

        proc = await asyncio.create_subprocess_exec(
            self._bin,
            "--model",
            self._model_path,
            "--length-scale",
            str(self._length_scale),
            "--output-raw",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert proc.stdin is not None
        assert proc.stdout is not None

        proc.stdin.write(request.text.encode("utf-8"))
        await proc.stdin.drain()
        proc.stdin.close()

        seq = 0
        try:
            while True:
                if cancel_token and cancel_token.is_cancelled:
                    proc.kill()
                    return
                data = await proc.stdout.read(self._chunk_bytes)
                if not data:
                    break
                yield AudioChunk(
                    request_id=request.request_id,
                    turn_id=request.turn_id,
                    sequence=seq,
                    sample_rate=self._sample_rate,
                    payload=data,
                    is_final=False,
                )
                seq += 1

            rc = await proc.wait()
            if rc != 0:
                stderr = await proc.stderr.read() if proc.stderr else b""
                raise RuntimeError(
                    f"Piper failed ({rc}): {stderr.decode('utf-8', errors='replace').strip()}"
                )

            yield AudioChunk(
                request_id=request.request_id,
                turn_id=request.turn_id,
                sequence=seq,
                sample_rate=self._sample_rate,
                payload=b"",
                is_final=True,
            )
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()


class KokoroTTSProvider:
    """Local Kokoro 82M ONNX TTS adapter (lazy-imported)."""

    name = "kokoro"

    def __init__(
        self,
        model_path: str | None = None,
        voices_path: str | None = None,
        voice: str = "af_heart",
        sample_rate: int = 24000,
    ) -> None:
        self._model_path = model_path
        self._voices_path = voices_path
        self._voice = voice
        self._sample_rate = sample_rate
        self._engine: Any | None = None

    def _load(self) -> Any:
        if self._engine is not None:
            return self._engine
        if not self._model_path or not self._voices_path:
            raise RuntimeError("Kokoro model_path and voices_path must be configured.")
        try:
            from kokoro_onnx import Kokoro
        except ImportError as exc:
            raise RuntimeError("kokoro-onnx is not installed.") from exc
        self._engine = Kokoro(self._model_path, self._voices_path)
        return self._engine

    async def synthesize(
        self,
        request: TTSRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[AudioChunk]:
        import numpy as np

        engine = self._load()
        lang = request.language
        if lang == "en":
            lang = "en-gb" if self._voice.startswith("b") else "en-us"
        samples, sr = await asyncio.to_thread(
            engine.create, request.text, voice=self._voice, speed=1.0, lang=lang
        )
        if cancel_token and cancel_token.is_cancelled:
            return
        pcm16 = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
        yield AudioChunk(
            request_id=request.request_id,
            turn_id=request.turn_id,
            sequence=0,
            sample_rate=int(sr),
            payload=pcm16,
            is_final=True,
        )


class LocalTTSRouter:
    """Routes TTS requests across local-only providers with bounded fallback."""

    def __init__(self, providers: list[TTSProvider]) -> None:
        self._providers = list(providers)

    async def synthesize(
        self,
        request: TTSRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[AudioChunk]:
        last_err: Exception | None = None
        for provider in self._providers:
            if cancel_token and cancel_token.is_cancelled:
                return
            emitted = False
            try:
                async for chunk in provider.synthesize(request, cancel_token=cancel_token):
                    emitted = True
                    yield chunk
                return
            except Exception as exc:
                last_err = exc
                logger.warning("Local TTS provider %s failed: %s", provider.name, exc)
                if emitted:
                    raise
        if last_err is not None:
            raise last_err
        raise RuntimeError("No local TTS providers configured.")
