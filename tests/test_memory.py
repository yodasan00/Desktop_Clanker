"""Tests for SecretFilter, CloudContextFilter, MemoryExtractor, and SQLiteMemoryRepository."""

import pytest

from clanker_core.config.settings import PrivacyMode
from clanker_core.memory.extractor import MemoryExtractor
from clanker_core.memory.filters import CloudContextFilter, SecretFilter
from clanker_core.memory.models import MemoryItem, MemorySensitivity
from clanker_core.memory.sqlite_repo import SQLiteMemoryRepository


def test_secret_filter_detects_credentials() -> None:
    assert SecretFilter.contains_secret("my password is hunter2") is True
    assert SecretFilter.contains_secret("AIzaFakeKey12345678901234567890") is True
    assert SecretFilter.contains_secret("sk-1234567890abcdef1234") is True
    assert SecretFilter.contains_secret("I like espresso") is False


def test_cloud_context_filter_privacy_modes() -> None:
    priv = MemoryItem(content="User lives in Pune", sensitivity=MemorySensitivity.PRIVATE)
    pub = MemoryItem(content="User likes sci-fi", sensitivity=MemorySensitivity.SHAREABLE)
    secret = MemoryItem(content="api_key=12345", sensitivity=MemorySensitivity.SHAREABLE)

    assert len(CloudContextFilter.filter_memories([priv, pub, secret], PrivacyMode.STRICT_LOCAL)) == 2
    filtered = CloudContextFilter.filter_memories([priv, pub, secret], PrivacyMode.CLOUD_FILTERED)
    assert [m.content for m in filtered] == ["User likes sci-fi"]
    full = CloudContextFilter.filter_memories([priv, pub, secret], PrivacyMode.CLOUD_FULL)
    assert len(full) == 2


def test_sqlite_repo_persists_across_restart_and_deduplicates(tmp_path) -> None:
    db_file = tmp_path / "mem.db"
    repo = SQLiteMemoryRepository(db_file)
    id1 = repo.add_memory(MemoryItem(content="My name is Alex", confidence=0.7))
    id2 = repo.add_memory(MemoryItem(content="my   name is alex", confidence=0.95))
    assert id1 == id2
    repo.close()

    # Reopen to verify persistence across restart
    repo2 = SQLiteMemoryRepository(db_file)
    items = repo2.list_memories()
    assert len(items) == 1
    assert items[0].confidence == 0.95

    assert repo2.update_memory(id1, "User prefers Alex") is True
    hits = repo2.search("Alex")
    assert len(hits) == 1
    assert hits[0].content == "User prefers Alex"

    assert repo2.delete_memory(id1) is True
    assert repo2.list_memories() == []
    repo2.close()


def test_sqlite_repo_rejects_secrets(tmp_path) -> None:
    repo = SQLiteMemoryRepository(tmp_path / "mem.db")
    with pytest.raises(ValueError):
        repo.add_memory(MemoryItem(content="my password is secret123"))
    repo.close()


def test_memory_extractor_skips_secrets() -> None:
    extractor = MemoryExtractor()
    assert extractor.extract("Remember that my password is 12345") == []
    items = extractor.extract("My name is Sam and I like robotics.")
    assert len(items) == 2
