"""Secret detection and cloud-context privacy filtering."""

import re

from clanker_core.config.settings import PrivacyMode
from clanker_core.memory.models import MemoryItem, MemorySensitivity, MemoryStatus


class SecretFilter:
    """Rejects credentials, tokens, passwords, and private keys."""

    _PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
        re.compile(r"sk-[0-9A-Za-z\-_]{16,}"),
        re.compile(r"ghp_[0-9A-Za-z]{20,}"),
        re.compile(r"(?i)bearer\s+[0-9A-Za-z\-._~+/]+=*"),
        re.compile(r"(?i)(?:password|passcode|pin|secret|api[_-]?key|token)\s*(?:is|=|:)\s*\S+"),
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    )

    @classmethod
    def contains_secret(cls, text: str) -> bool:
        """Return True if *text* appears to contain a secret or credential."""
        return any(pattern.search(text) for pattern in cls._PATTERNS)


class CloudContextFilter:
    """Filters memories before sending context to cloud LLM providers."""

    @staticmethod
    def filter_memories(
        memories: list[MemoryItem],
        privacy_mode: PrivacyMode,
    ) -> list[MemoryItem]:
        """Return memories permitted under *privacy_mode*, excluding any secrets."""
        active = [
            m
            for m in memories
            if m.status == MemoryStatus.ACTIVE
            and not SecretFilter.contains_secret(m.content)
        ]
        if privacy_mode == PrivacyMode.STRICT_LOCAL:
            return active
        if privacy_mode == PrivacyMode.CLOUD_FILTERED:
            return [m for m in active if m.sensitivity == MemorySensitivity.SHAREABLE]
        return active
