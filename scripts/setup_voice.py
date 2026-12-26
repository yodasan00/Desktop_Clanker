"""Download local Windows STT (whisper.cpp) and TTS (Piper) binaries and models.

Files are placed under ./models/ (gitignored). Re-running skips existing files.
Note: Check individual voice model licenses (e.g., Lessac is non-commercial).
"""

from pathlib import Path
import zipfile

import httpx

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"

ASSETS = {
    "whisper_zip": (
        "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip",
        MODELS_DIR / "whisper_bin.zip",
    ),
    "whisper_model": (
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin",
        MODELS_DIR / "whisper" / "ggml-small.en-q5_1.bin",
    ),
    "kokoro_model": (
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
        MODELS_DIR / "kokoro" / "kokoro-v1.0.onnx",
    ),
    "kokoro_voices": (
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
        MODELS_DIR / "kokoro" / "voices-v1.0.bin",
    ),
    "piper_zip": (
        "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip",
        MODELS_DIR / "piper_bin.zip",
    ),
    "piper_voice": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alan/medium/en_GB-alan-medium.onnx",
        MODELS_DIR / "piper" / "en_GB-alan-medium.onnx",
    ),
    "piper_voice_cfg": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alan/medium/en_GB-alan-medium.onnx.json",
        MODELS_DIR / "piper" / "en_GB-alan-medium.onnx.json",
    ),
}


def download(url: str, dest: Path) -> None:
    if dest.exists():
        print(f"[skip] {dest.relative_to(ROOT)} already exists")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[download] {url} -> {dest.relative_to(ROOT)}")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as resp:
        resp.raise_for_status()
        with dest.open("wb") as fh:
            for chunk in resp.iter_bytes(chunk_size=65536):
                fh.write(chunk)


def extract_zip(zip_path: Path, target_dir: Path) -> None:
    if target_dir.exists() and any(target_dir.iterdir()):
        print(f"[skip] {target_dir.relative_to(ROOT)} already extracted")
        return
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"[extract] {zip_path.name} -> {target_dir.relative_to(ROOT)}")
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target_dir)


def find_exe(base_dir: Path, name: str) -> Path | None:
    matches = list(base_dir.rglob(name))
    return matches[0] if matches else None


def main() -> None:
    for url, dest in ASSETS.values():
        download(url, dest)

    whisper_dir = MODELS_DIR / "whisper_bin"
    piper_dir = MODELS_DIR / "piper_bin"
    extract_zip(ASSETS["whisper_zip"][1], whisper_dir)
    extract_zip(ASSETS["piper_zip"][1], piper_dir)

    whisper_exe = find_exe(whisper_dir, "whisper-cli.exe")
    piper_exe = find_exe(piper_dir, "piper.exe")

    print("\n--- Add these lines to your .env ---")
    if whisper_exe:
        print(f"CLANKER_WHISPER_CPP_BIN={whisper_exe.as_posix()}")
    print(f"CLANKER_WHISPER_MODEL_PATH={ASSETS['whisper_model'][1].as_posix()}")
    if piper_exe:
        print(f"CLANKER_PIPER_BIN={piper_exe.as_posix()}")
    print(f"CLANKER_PIPER_MODEL_PATH={ASSETS['piper_voice'][1].as_posix()}")
    print("CLANKER_TTS_PRIMARY=kokoro")
    print(f"CLANKER_KOKORO_MODEL_PATH={ASSETS['kokoro_model'][1].as_posix()}")
    print(f"CLANKER_KOKORO_VOICES_PATH={ASSETS['kokoro_voices'][1].as_posix()}")
    print("CLANKER_KOKORO_VOICE=am_michael")


if __name__ == "__main__":
    main()
