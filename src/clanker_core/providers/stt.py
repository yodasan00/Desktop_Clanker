"""Local Speech-to-Text (STT) provider interface and whisper.cpp adapter."""

import array
import asyncio
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import shutil
import tempfile
from typing import Protocol, runtime_checkable
import wave

from clanker_core.audio.backends import resample_pcm16
from clanker_core.audio.models import AudioSource, Transcript

logger = logging.getLogger(__name__)


@runtime_checkable
class STTProvider(Protocol):
    """Protocol for transcribing 16 kHz mono PCM16 audio into text."""

    name: str

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = 16000,
        source: AudioSource = AudioSource.PUSH_TO_TALK,
    ) -> Transcript: ...


class WhisperCppSTTProvider:
    """Local whisper.cpp CLI adapter with immediate temp-file cleanup (no retention)."""

    name = "whisper_cpp"

    def __init__(
        self,
        whisper_bin: str = "whisper-cli",
        model_path: str | None = None,
        timeout_s: float = 45.0,
        prompt: str = "Hey Clanker, Yaad.",
    ) -> None:
        self._bin = whisper_bin
        self._model_path = model_path
        self._timeout_s = timeout_s
        self._prompt = prompt

    @staticmethod
    def _normalize_gain(pcm16: bytes) -> bytes:
        if len(pcm16) < 2:
            return pcm16
        samples = array.array("h")
        samples.frombytes(pcm16)
        peak = max((abs(s) for s in samples), default=0)
        if peak < 100 or peak >= 16384:
            return pcm16
        gain = min(12.0, 24000.0 / float(peak))
        out = array.array("h", (max(-32768, min(32767, int(s * gain))) for s in samples))
        return out.tobytes()

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = 16000,
        source: AudioSource = AudioSource.PUSH_TO_TALK,
    ) -> Transcript:
        if not self._model_path:
            raise RuntimeError("CLANKER_WHISPER_MODEL_PATH is not configured.")

        started_at = datetime.now(timezone.utc)
        pcm16 = (
            resample_pcm16(audio_pcm16, sample_rate, 16000)
            if sample_rate != 16000
            else audio_pcm16
        )
        pcm16 = self._normalize_gain(pcm16)

        fd, tmp_path = tempfile.mkstemp(suffix=".wav", prefix="clanker_stt_")
        os.close(fd)
        try:
            with wave.open(tmp_path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(pcm16)

            whisper_bin = self._bin
            if not Path(whisper_bin).exists() and shutil.which(whisper_bin) is None:
                local_bin = Path("models/whisper_bin/Release/whisper-cli.exe")
                if local_bin.exists():
                    whisper_bin = str(local_bin)

            cmd = [
                whisper_bin,
                "-m",
                self._model_path,
                "-f",
                tmp_path,
                "-nt",
                "-np",
            ]
            if self._prompt:
                cmd.extend(["--prompt", self._prompt])

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=self._timeout_s
                )
            except asyncio.TimeoutError as exc:
                proc.kill()
                await proc.wait()
                raise RuntimeError(
                    f"whisper.cpp timed out after {self._timeout_s:.0f}s"
                ) from exc
            if proc.returncode != 0:
                err_msg = stderr.decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"whisper.cpp failed ({proc.returncode}): {err_msg}")

            text = stdout.decode("utf-8", errors="replace").strip()
            return Transcript(
                text=text,
                language="en",
                started_at=started_at,
                ended_at=datetime.now(timezone.utc),
                source=source,
            )
        finally:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                logger.warning("Failed to delete temp STT audio file %s", tmp_path)
