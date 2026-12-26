"""Transactional SQLite memory repository with migrations and deduplication."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from clanker_core.memory.filters import SecretFilter
from clanker_core.memory.models import (
    MemoryCategory,
    MemoryItem,
    MemorySensitivity,
    MemoryStatus,
)

_MIGRATION_V1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    normalized_content TEXT NOT NULL,
    category TEXT NOT NULL,
    source_conversation_id TEXT,
    source_turn_id TEXT,
    confidence REAL NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_accessed_at TEXT NOT NULL,
    sensitivity TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_memories_status_norm
    ON memories (status, normalized_content);
"""


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


class SQLiteMemoryRepository:
    """SQLite-backed persistent memory store."""

    def __init__(self, db_path: str | Path = "clanker_memory.db") -> None:
        self._db_path = str(db_path)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._apply_migrations()

    def _apply_migrations(self) -> None:
        with self._conn:
            self._conn.executescript(_MIGRATION_V1)
            row = self._conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = 1"
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (1, datetime.now(timezone.utc).isoformat()),
                )

    def _row_to_item(self, row: sqlite3.Row) -> MemoryItem:
        return MemoryItem(
            id=row["id"],
            content=row["content"],
            category=MemoryCategory(row["category"]),
            source_conversation_id=row["source_conversation_id"],
            source_turn_id=row["source_turn_id"],
            confidence=row["confidence"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            last_accessed_at=datetime.fromisoformat(row["last_accessed_at"]),
            sensitivity=MemorySensitivity(row["sensitivity"]),
            status=MemoryStatus(row["status"]),
        )

    def add_memory(self, item: MemoryItem) -> str:
        """Persist *item* or deduplicate against an existing active memory."""
        if SecretFilter.contains_secret(item.content):
            raise ValueError("Refusing to store memory containing a secret or credential.")

        norm = _normalize(item.content)
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._conn:
            existing = self._conn.execute(
                "SELECT id, confidence FROM memories WHERE status = ? AND normalized_content = ?",
                (MemoryStatus.ACTIVE.value, norm),
            ).fetchone()
            if existing is not None:
                new_conf = max(existing["confidence"], item.confidence)
                self._conn.execute(
                    "UPDATE memories SET confidence = ?, updated_at = ?, last_accessed_at = ? WHERE id = ?",
                    (new_conf, now_iso, now_iso, existing["id"]),
                )
                return str(existing["id"])

            self._conn.execute(
                """
                INSERT INTO memories (
                    id, content, normalized_content, category,
                    source_conversation_id, source_turn_id, confidence,
                    created_at, updated_at, last_accessed_at,
                    sensitivity, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    item.content,
                    norm,
                    item.category.value,
                    item.source_conversation_id,
                    item.source_turn_id,
                    item.confidence,
                    item.created_at.isoformat(),
                    item.updated_at.isoformat(),
                    item.last_accessed_at.isoformat(),
                    item.sensitivity.value,
                    item.status.value,
                ),
            )
        return item.id

    def search(self, query: str, limit: int = 5) -> list[MemoryItem]:
        """Retrieve active memories matching keywords in *query*."""
        tokens = [t for t in _normalize(query).split() if len(t) >= 2]
        rows = self._conn.execute(
            "SELECT * FROM memories WHERE status = ? ORDER BY updated_at DESC LIMIT 200",
            (MemoryStatus.ACTIVE.value,),
        ).fetchall()

        scored: list[tuple[float, MemoryItem]] = []
        for row in rows:
            item = self._row_to_item(row)
            norm_content = row["normalized_content"]
            if not tokens:
                scored.append((item.confidence, item))
                continue
            hits = sum(1 for tok in tokens if tok in norm_content)
            if hits > 0:
                scored.append((hits + item.confidence, item))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        top = [item for _, item in scored[:limit]]

        if top:
            now_iso = datetime.now(timezone.utc).isoformat()
            with self._conn:
                for item in top:
                    self._conn.execute(
                        "UPDATE memories SET last_accessed_at = ? WHERE id = ?",
                        (now_iso, item.id),
                    )
        return top

    def list_memories(
        self, include_deleted: bool = False, limit: int = 50
    ) -> list[MemoryItem]:
        """List stored memories ordered by most recently updated."""
        if include_deleted:
            rows = self._conn.execute(
                "SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM memories WHERE status != ? ORDER BY updated_at DESC LIMIT ?",
                (MemoryStatus.DELETED.value, limit),
            ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def update_memory(self, memory_id: str, new_content: str) -> bool:
        """Update the content of an active memory."""
        if SecretFilter.contains_secret(new_content):
            raise ValueError("Refusing to store memory containing a secret or credential.")
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE memories
                SET content = ?, normalized_content = ?, updated_at = ?
                WHERE id = ? AND status != ?
                """,
                (
                    new_content,
                    _normalize(new_content),
                    now_iso,
                    memory_id,
                    MemoryStatus.DELETED.value,
                ),
            )
            return cur.rowcount > 0

    def delete_memory(self, memory_id: str) -> bool:
        """Soft-delete a memory record by ID."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                "UPDATE memories SET status = ?, updated_at = ? WHERE id = ? AND status != ?",
                (
                    MemoryStatus.DELETED.value,
                    now_iso,
                    memory_id,
                    MemoryStatus.DELETED.value,
                ),
            )
            return cur.rowcount > 0

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
