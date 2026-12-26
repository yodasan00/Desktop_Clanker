"""M6 Benchmark Harness for Clanker (Windows dev PC & Raspberry Pi 4 ARM64).

Measures system info, CPU temperature (on Pi), TTS RTF (Kokoro & Piper),
STT latency/RTF (whisper.cpp), and Ollama tokens/sec if running.
"""

import asyncio
import os
from pathlib import Path
import platform
import time

from clanker_core.audio.models import TTSRequest
from clanker_core.config.settings import ClankerSettings
from clanker_core.providers.base import LLMRequest
from clanker_core.providers.ollama import OllamaLLMProvider
from clanker_core.providers.stt import WhisperCppSTTProvider
from clanker_core.providers.tts import KokoroTTSProvider, PiperTTSProvider

_BENCH_TEXT = "Hey Yaad, this is a quick hardware benchmark to measure synthesis speed."


def read_cpu_temp_c() -> str:
    thermal = Path("/sys/class/thermal/thermal_zone0/temp")
    if thermal.exists():
        try:
            milli_c = int(thermal.read_text().strip())
            return f"{milli_c / 1000.0:.1f} C"
        except ValueError:
            pass
    return "N/A"


def read_total_ram_gb() -> str:
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        for line in meminfo.read_text().splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return f"{kb / (1024 * 1024):.2f} GB"
    return "N/A"


async def bench_tts(name: str, provider) -> tuple[bytes, int] | None:
    t0 = time.perf_counter()
    try:
        chunks = [c async for c in provider.synthesize(TTSRequest(turn_id="bench", text=_BENCH_TEXT))]
    except Exception as exc:
        print(f"[TTS {name}] skipped/error: {exc}")
        return None
    elapsed = time.perf_counter() - t0
    pcm = b"".join(c.payload for c in chunks)
    sr = chunks[0].sample_rate if chunks else 22050
    audio_dur = len(pcm) / (2.0 * sr) if pcm else 0.0
    rtf = elapsed / audio_dur if audio_dur > 0 else 0.0
    print(f"[TTS {name}] elapsed={elapsed:.2f}s | audio={audio_dur:.2f}s | RTF={rtf:.2f}")
    return pcm, sr


async def bench_stt(settings: ClankerSettings, pcm: bytes, sr: int) -> None:
    if not settings.whisper_model_path:
        print("[STT whisper.cpp] skipped (CLANKER_WHISPER_MODEL_PATH not set)")
        return
    stt = WhisperCppSTTProvider(
        whisper_bin=settings.whisper_cpp_bin,
        model_path=settings.whisper_model_path,
    )
    t0 = time.perf_counter()
    try:
        tr = await stt.transcribe(pcm, sample_rate=sr)
        elapsed = time.perf_counter() - t0
        audio_dur = len(pcm) / (2.0 * sr)
        rtf = elapsed / audio_dur if audio_dur > 0 else 0.0
        print(f"[STT whisper.cpp] elapsed={elapsed:.2f}s | RTF={rtf:.2f} | text={tr.text!r}")
    except Exception as exc:
        print(f"[STT whisper.cpp] error: {type(exc).__name__}: {exc}")


async def bench_ollama(settings: ClankerSettings) -> None:
    ol = OllamaLLMProvider(base_url=settings.ollama_base_url, model=settings.ollama_model)
    if not await ol.health_check():
        print("[LLM Ollama] skipped (not running)")
        return
    t0 = time.perf_counter()
    tokens = 0
    try:
        async for ev in ol.generate(LLMRequest(turn_id="bench", user_text="Say one short sentence.")):
            if ev.text_delta:
                tokens += 1
        elapsed = time.perf_counter() - t0
        tps = tokens / elapsed if elapsed > 0 else 0.0
        print(f"[LLM Ollama {settings.ollama_model}] chunks={tokens} | elapsed={elapsed:.2f}s | {tps:.1f} chunks/s")
    except Exception as exc:
        print(f"[LLM Ollama] error: {type(exc).__name__}: {exc}")


async def main() -> None:
    settings = ClankerSettings()
    print("=== Clanker M6 Benchmark ===")
    print(f"Platform: {platform.system()} {platform.machine()} | CPUs={os.cpu_count()} | RAM={read_total_ram_gb()} | Temp={read_cpu_temp_c()}")

    sample_audio: tuple[bytes, int] | None = None

    if settings.kokoro_model_path and settings.kokoro_voices_path:
        kokoro = KokoroTTSProvider(
            model_path=settings.kokoro_model_path,
            voices_path=settings.kokoro_voices_path,
            voice=settings.kokoro_voice,
        )
        sample_audio = await bench_tts("Kokoro", kokoro)

    if settings.piper_model_path:
        piper = PiperTTSProvider(
            piper_bin=settings.piper_bin,
            model_path=settings.piper_model_path,
            length_scale=settings.piper_length_scale,
        )
        piper_audio = await bench_tts("Piper", piper)
        if sample_audio is None:
            sample_audio = piper_audio

    if sample_audio is not None:
        await bench_stt(settings, sample_audio[0], sample_audio[1])

    await bench_ollama(settings)
    print(f"Post-benchmark Temp: {read_cpu_temp_c()}")


if __name__ == "__main__":
    asyncio.run(main())
