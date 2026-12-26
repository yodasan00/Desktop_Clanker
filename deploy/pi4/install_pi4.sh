#!/usr/bin/env bash
set -euo pipefail

# Clanker M6 Raspberry Pi 4 (ARM64 Bookworm) Setup Script
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

echo "=== 1. Installing system packages ==="
sudo apt-get update
sudo apt-get install -y \
  python3-venv python3-dev build-essential cmake git swig liblgpio-dev \
  libportaudio2 portaudio19-dev mpv alsa-utils

echo "=== 2. Creating Python venv & installing Clanker ==="
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[cloud,audio,device,music]"
.venv/bin/pip install kokoro-onnx gpiozero lgpio

echo "=== 3. Building whisper.cpp natively for ARM64 ==="
mkdir -p models/whisper models/kokoro models/piper
if [ ! -d "models/whisper_src" ]; then
  git clone --depth 1 https://github.com/ggml-org/whisper.cpp.git models/whisper_src
fi
cmake -B models/whisper_src/build models/whisper_src -DCMAKE_BUILD_TYPE=Release
cmake --build models/whisper_src/build --config Release -j"$(nproc)"

echo "=== 4. Downloading whisper small.en-q5_1 + Kokoro 82M ==="
if [ ! -f "models/whisper/ggml-small.en-q5_1.bin" ]; then
  curl -L -o models/whisper/ggml-small.en-q5_1.bin \
    https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin
fi
if [ ! -f "models/kokoro/kokoro-v1.0.onnx" ]; then
  curl -L -o models/kokoro/kokoro-v1.0.onnx \
    https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
fi
if [ ! -f "models/kokoro/voices-v1.0.bin" ]; then
  curl -L -o models/kokoro/voices-v1.0.bin \
    https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
fi

echo "=== Setup complete! ==="
echo "Next:"
echo "  1. Configure I2S in /boot/firmware/config.txt (see deploy/pi4/config_i2s.txt)"
echo "  2. Update .env with:"
echo "     CLANKER_WHISPER_CPP_BIN=$ROOT_DIR/models/whisper_src/build/bin/whisper-cli"
echo "     CLANKER_WHISPER_MODEL_PATH=$ROOT_DIR/models/whisper/ggml-small.en-q5_1.bin"
echo "     CLANKER_TTS_PRIMARY=kokoro"
echo "     CLANKER_KOKORO_MODEL_PATH=$ROOT_DIR/models/kokoro/kokoro-v1.0.onnx"
echo "     CLANKER_KOKORO_VOICES_PATH=$ROOT_DIR/models/kokoro/voices-v1.0.bin"
echo "     CLANKER_DEVICE_TRANSPORT=serial"
echo "     CLANKER_DEVICE_SERIAL_PORT=/dev/ttyUSB0"
echo "  3. Run benchmark: .venv/bin/python scripts/benchmark_pi4.py"
echo "  4. Install systemd service: sudo cp deploy/pi4/clanker.service /etc/systemd/system/"
