"""Tests for configuration settings and secret-redacting logging."""

import logging

from clanker_core.config.logging import SecretRedactingFilter
from clanker_core.config.settings import ClankerSettings, GeminiTier, PrivacyMode


def test_settings_defaults(monkeypatch) -> None:
    monkeypatch.delenv("CLANKER_GEMINI_API_KEY", raising=False)
    settings = ClankerSettings(_env_file=None)
    assert settings.privacy_mode == PrivacyMode.CLOUD_FILTERED
    assert settings.gemini_tier == GeminiTier.FREE
    assert settings.has_gemini_key() is False


def test_settings_with_api_key() -> None:
    settings = ClankerSettings(_env_file=None, gemini_api_key="AIzaFakeKey12345678901234567890")
    assert settings.has_gemini_key() is True


def test_secret_redacting_filter() -> None:
    filt = SecretRedactingFilter(explicit_secrets=["my-super-secret-value"])
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Key AIzaSyFakeKeyForUnitTests123456789 and Bearer tok_12345 and my-super-secret-value",
        args=(),
        exc_info=None,
    )
    assert filt.filter(record) is True
    assert "AIza" not in record.msg
    assert "tok_12345" not in record.msg
    assert "my-super-secret-value" not in record.msg
    assert "[REDACTED]" in record.msg
