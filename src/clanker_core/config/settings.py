"""Typed application settings loaded from environment variables or .env."""

from enum import Enum

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class PrivacyMode(str, Enum):
    """Controls whether cloud providers may be called and with what context."""

    STRICT_LOCAL = "strict_local"
    CLOUD_FILTERED = "cloud_filtered"
    CLOUD_FULL = "cloud_full"


class ProviderPreference(str, Enum):
    """Preferred LLM provider routing strategy."""

    AUTO = "auto"
    GEMINI = "gemini"
    OPENROUTER = "openrouter"
    OLLAMA = "ollama"


class GeminiTier(str, Enum):
    """Gemini API billing tier, used to enforce free-tier privacy warnings."""

    FREE = "free"
    PAID = "paid"


class ClankerSettings(BaseSettings):
    """Runtime configuration for Clanker."""

    model_config = SettingsConfigDict(
        env_prefix="CLANKER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    privacy_mode: PrivacyMode = PrivacyMode.CLOUD_FILTERED
    preferred_provider: ProviderPreference = ProviderPreference.AUTO

    # Gemini (online)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str | None = "gemini-3.1-flash-lite"
    gemini_tier: GeminiTier = GeminiTier.FREE
    gemini_timeout_s: float = Field(default=15.0, gt=0.0)

    # OpenRouter (online)
    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openrouter/auto"
    openrouter_timeout_s: float = Field(default=20.0, gt=0.0)

    # Ollama (local)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:1.5b"
    ollama_timeout_s: float = Field(default=30.0, gt=0.0)

    # Router resilience
    circuit_breaker_threshold: int = Field(default=3, ge=1)
    circuit_breaker_cooldown_s: float = Field(default=60.0, gt=0.0)

    # Memory
    memory_db_path: str = "clanker_memory.db"
    auto_memory_enabled: bool = True

    # Audio & Voice (hardware-agnostic defaults; override per device)
    audio_input_sample_rate: int = 16000
    audio_output_sample_rate: int = 22050
    audio_channels: int = 1
    audio_frame_ms: int = 30
    audio_input_device: str | int | None = None
    audio_output_device: str | int | None = None
    wake_word_enabled: bool = False
    wake_word_model_path: str | None = None
    wake_word_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    barge_in_enabled: bool = True
    follow_up_window_s: float = Field(default=5.0, ge=0.0)

    # Local STT (whisper.cpp)
    whisper_cpp_bin: str = "whisper-cli"
    whisper_model_path: str | None = None

    # Local-only TTS (Piper / Kokoro)
    tts_primary: str = "piper"
    piper_bin: str = "piper"
    piper_model_path: str | None = None
    piper_length_scale: float = Field(default=1.05, ge=0.5, le=2.0)
    kokoro_model_path: str | None = None
    kokoro_voices_path: str | None = None
    kokoro_voice: str = "am_michael"
    robot_voice_enabled: bool = True
    robot_voice_mix: float = Field(default=0.65, ge=0.0, le=1.0)

    # Device gateway (semantic expressions only; no servo mapping here)
    device_transport: str = "simulated"
    device_ws_url: str = "ws://localhost:8765/ws"
    device_serial_port: str | None = None
    device_serial_baud: int = 115200
    device_reconnect_max_s: float = Field(default=10.0, gt=0.0)

    # Music skills (yt-dlp + mpv)
    ytdlp_bin: str = "yt-dlp"
    mpv_bin: str = "mpv"

    # Raspberry Pi 4 GPIO controls (optional)
    pi_gpio_enabled: bool = False
    pi_ptt_gpio: int = 17
    pi_mode_switch_gpio: int = 27

    # Logging
    log_level: str = "INFO"

    def has_gemini_key(self) -> bool:
        """Return True if a non-empty Gemini API key is configured."""
        return bool(
            self.gemini_api_key is not None
            and self.gemini_api_key.get_secret_value().strip()
        )

    def has_openrouter_key(self) -> bool:
        """Return True if a non-empty OpenRouter API key is configured."""
        return bool(
            self.openrouter_api_key is not None
            and self.openrouter_api_key.get_secret_value().strip()
        )
