"""Typed skill contracts, permission levels, and structured results."""

from collections.abc import Awaitable, Callable
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


class PermissionLevel(str, Enum):
    """Safety tier governing how a skill may be invoked."""

    READ_ONLY = "read_only"
    CONFIRM_REQUIRED = "confirm_required"
    BLOCKED = "blocked"


class SkillResult(BaseModel):
    """Structured result returned by skill execution."""

    ok: bool
    output: Any = None
    error: str | None = None
    requires_confirmation: bool = False


ConfirmationHandler = Callable[[str, dict[str, Any]], Awaitable[bool]]


@runtime_checkable
class Skill(Protocol):
    """Protocol implemented by all allowlisted Clanker skills."""

    name: str
    description: str
    permission: PermissionLevel
    args_model: type[BaseModel]
    timeout_s: float

    async def execute(self, args: BaseModel) -> SkillResult: ...
