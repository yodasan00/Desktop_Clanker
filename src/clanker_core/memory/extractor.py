"""Post-turn candidate memory extractor with secret rejection."""

import re

from clanker_core.memory.filters import SecretFilter
from clanker_core.memory.models import (
    MemoryCategory,
    MemoryItem,
    MemorySensitivity,
)


class MemoryExtractor:
    """Extracts durable, non-secret user facts/preferences from user utterances."""

    _RULES: tuple[tuple[re.Pattern[str], MemoryCategory, float], ...] = (
        (
            re.compile(r"(?i)\b(?:my name is|call me)\s+([A-Za-z0-9 _'-]{2,32})"),
            MemoryCategory.USER_PROFILE,
            0.95,
        ),
        (
            re.compile(r"(?i)\bi (?:really )?(?:like|love|prefer|enjoy)\s+([^.!?\n]{3,80})"),
            MemoryCategory.USER_PROFILE,
            0.85,
        ),
        (
            re.compile(r"(?i)\bi (?:live in|am from|work as)\s+([^.!?\n]{3,80})"),
            MemoryCategory.USER_PROFILE,
            0.85,
        ),
        (
            re.compile(r"(?i)\bremember(?: that)?\s+([^.!?\n]{4,120})"),
            MemoryCategory.SEMANTIC,
            0.90,
        ),
    )

    def extract(
        self,
        user_text: str,
        conversation_id: str | None = None,
        turn_id: str | None = None,
    ) -> list[MemoryItem]:
        """Extract candidate MemoryItems from *user_text*, rejecting any secrets."""
        if not user_text or SecretFilter.contains_secret(user_text):
            return []

        candidates: list[MemoryItem] = []
        seen_contents: set[str] = set()

        for pattern, category, confidence in self._RULES:
            for match in pattern.finditer(user_text):
                phrase = match.group(0).strip().rstrip(".,!?")
                norm = phrase.lower()
                if norm in seen_contents or SecretFilter.contains_secret(phrase):
                    continue
                seen_contents.add(norm)
                candidates.append(
                    MemoryItem(
                        content=phrase,
                        category=category,
                        source_conversation_id=conversation_id,
                        source_turn_id=turn_id,
                        confidence=confidence,
                        sensitivity=MemorySensitivity.PRIVATE,
                    )
                )
        return candidates
