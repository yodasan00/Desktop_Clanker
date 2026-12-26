"""Memory data models and repository protocol."""

from datetime import datetime, timezone
from enum import Enum
from typing import Protocol, runtime_checkable
from uuid import uuid4

from pydantic import BaseModel, Field


class MemoryCategory(str, Enum):
    """Classification of stored memories."""

    USER_PROFILE = "user_profile"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    RELATIONSHIP = "relationship"


class MemorySensitivity(str, Enum):
    """Controls whether a memory may be included in filtered cloud prompts."""

    PRIVATE = "private"
    SHAREABLE = "shareable"


class MemoryStatus(str, Enum):
    """Lifecycle status of a memory record."""

    ACTIVE = "active"
    SUPERSEDED = "superseded"
    DELETED = "deleted"


class MemoryItem(BaseModel):
    """Persistent memory record with provenance and confidence."""

    id: str = Field(default_factory=lambda: uuid4().hex)
    content: str
    category: MemoryCategory = MemoryCategory.SEMANTIC
    source_conversation_id: str | None = None
    source_turn_id: str | None = None
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_accessed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    sensitivity: MemorySensitivity = MemorySensitivity.PRIVATE
    status: MemoryStatus = MemoryStatus.ACTIVE


@runtime_checkable
class MemoryRepository(Protocol):
    """Protocol for persistent memory storage backends."""

    def add_memory(self, item: MemoryItem) -> str: ...

    def search(self, query: str, limit: int = 5) -> list[MemoryItem]: ...

    def list_memories(
        self, include_deleted: bool = False, limit: int = 50
    ) -> list[MemoryItem]: ...

    def update_memory(self, memory_id: str, new_content: str) -> bool: ...

    def delete_memory(self, memory_id: str) -> bool: ...
