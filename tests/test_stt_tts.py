"""Tests for WhisperCppSTTProvider, PiperTTSProvider, and LocalTTSRouter."""

import asyncio
from pathlib import Path

import pytest

from clanker_core.audio.models import AudioChunk, TTSRequest
from clanker_core.providers.base import TurnCancellationToken
from clanker_core.providers.stt import WhisperCppSTTProvider
from clanker_core.providers.tts import LocalTTSRouter, PiperTTSProvider, TTSProvider


class _FakeProcess:
    def __init__(self, stdout_data: bytes = b"", returncode: int = 0) -> None:
        self._stdout_data = stdout_data
        self.returncode = returncode
        self.stdin = _FakeStdin()
        self.stdout = _FakeStdout(stdout_data)
        self.stderr = _FakeStdout(b"")

    async def communicate(self):
        return self._stdout_data, b""

    async def wait(self) -> int:
        return self.returncode

    def kill(self) -> None:
        self.returncode = -9


class _FakeStdin:
    def write(self, _data: bytes) -> None:
        pass

    async def drain(self) -> None:
        pass

    def close(self) -> None:
        pass


class _FakeStdout:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    async def read(self, n: int = -1) -> bytes:
        if self._pos >= len(self._data):
            return b""
        if n < 0:
            chunk = self._data[self._pos :]
            self._pos = len(self._data)
            return chunk
        chunk = self._data[self._pos : self._pos + n]
        self._pos += len(chunk)
        return chunk


async def test_whisper_cpp_stt_transcribes_and_deletes_temp_file(monkeypatch, tmp_path) -> None:
    created_paths: list[str] = []

    async def fake_exec(*args, **_kwargs):
        # Capture the -f <tmp_path> argument
        idx = list(args).index("-f")
        created_paths.append(args[idx + 1])
        assert Path(args[idx + 1]).exists()
        return _FakeProcess(stdout_data=b"Hey Clanker, status report.\n")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    stt = WhisperCppSTTProvider(model_path=str(tmp_path / "ggml-tiny.en.bin"))
    transcript = await stt.transcribe(b"\x00\x01" * 160, sample_rate=16000)

    assert transcript.text == "Hey Clanker, status report."
    assert len(created_paths) == 1
    # Ensure zero raw audio retention after transcription
    assert not Path(created_paths[0]).exists()


async def test_piper_tts_streams_chunks(monkeypatch, tmp_path) -> None:
    async def fake_exec(*_args, **_kwargs):
        return _FakeProcess(stdout_data=b"\x01\x02\x03\x04\x05\x06")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    piper = PiperTTSProvider(model_path=str(tmp_path / "voice.onnx"), chunk_bytes=4)
    chunks = [c async for c in piper.synthesize(TTSRequest(turn_id="t1", text="Hello"))]

    assert len(chunks) == 3  # 4 bytes, 2 bytes, final empty
    assert chunks[0].payload == b"\x01\x02\x03\x04"
    assert chunks[1].payload == b"\x05\x06"
    assert chunks[2].is_final is True


class _StubTTS:
    def __init__(self, name: str, fail: bool = False) -> None:
        self.name = name
        self._fail = fail

    async def synthesize(
        self,
        request: TTSRequest,
        cancel_token: TurnCancellationToken | None = None,
    ):
        _ = cancel_token
        if self._fail:
            raise RuntimeError(f"{self.name} unavailable")
        yield AudioChunk(request_id=request.request_id, turn_id=request.turn_id, payload=b"\x10\x20", is_final=True)


async def test_local_tts_router_falls_back_locally() -> None:
    providers: list[TTSProvider] = [_StubTTS("kokoro", fail=True), _StubTTS("piper", fail=False)]
    router = LocalTTSRouter(providers=providers)
    chunks = [c async for c in router.synthesize(TTSRequest(turn_id="t2", text="Hi"))]
    assert len(chunks) == 1
    assert chunks[0].payload == b"\x10\x20"
