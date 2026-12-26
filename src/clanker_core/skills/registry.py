"""Allowlisted SkillRegistry with schema validation, permissions, and timeouts."""

import asyncio
import logging
from typing import Any

from pydantic import ValidationError

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.skills.models import (
    ConfirmationHandler,
    PermissionLevel,
    Skill,
    SkillResult,
)

logger = logging.getLogger(__name__)


class SkillRegistry:
    """Manages registered skills and enforces schema, permission, and timeout safety."""

    def __init__(self, event_bus: EventBus | None = None) -> None:
        self._skills: dict[str, Skill] = {}
        self._bus = event_bus or EventBus()

    def register(self, skill: Skill) -> None:
        """Register an allowlisted *skill* by name."""
        if not skill.name or not skill.name.strip():
            raise ValueError("Skill name must be non-empty.")
        self._skills[skill.name] = skill

    def list_schemas(self) -> list[dict[str, Any]]:
        """Return JSON-schema tool definitions for all non-blocked registered skills."""
        schemas: list[dict[str, Any]] = []
        for skill in self._skills.values():
            if skill.permission == PermissionLevel.BLOCKED:
                continue
            schemas.append(
                {
                    "name": skill.name,
                    "description": skill.description,
                    "parameters": skill.args_model.model_json_schema(),
                }
            )
        return schemas

    async def execute(
        self,
        name: str,
        raw_arguments: dict[str, Any] | None = None,
        turn_id: str | None = None,
        confirm: ConfirmationHandler | None = None,
    ) -> SkillResult:
        """Validate arguments, check permissions, and execute *name* with a timeout."""
        skill = self._skills.get(name)
        if skill is None:
            return SkillResult(ok=False, error=f"Unknown or unregistered skill: {name}")

        if skill.permission == PermissionLevel.BLOCKED:
            await self._emit("skill.failed", turn_id, name, "blocked")
            return SkillResult(ok=False, error=f"Skill '{name}' is blocked by policy.")

        args_dict = raw_arguments if raw_arguments is not None else {}
        if not isinstance(args_dict, dict):
            await self._emit("skill.failed", turn_id, name, "invalid_arguments_type")
            return SkillResult(ok=False, error="Skill arguments must be a JSON object.")

        try:
            validated_args = skill.args_model.model_validate(args_dict)
        except ValidationError as exc:
            await self._emit("skill.failed", turn_id, name, "schema_validation_failed")
            return SkillResult(ok=False, error=f"Invalid arguments for '{name}': {exc}")

        if skill.permission == PermissionLevel.CONFIRM_REQUIRED:
            if confirm is None:
                return SkillResult(
                    ok=False,
                    requires_confirmation=True,
                    error=f"Confirmation required for skill '{name}'.",
                )
            approved = await confirm(name, validated_args.model_dump())
            if not approved:
                await self._emit("skill.failed", turn_id, name, "confirmation_denied")
                return SkillResult(
                    ok=False,
                    requires_confirmation=True,
                    error=f"User denied execution of '{name}'.",
                )

        await self._emit("skill.started", turn_id, name, "running")
        try:
            result = await asyncio.wait_for(
                skill.execute(validated_args),
                timeout=skill.timeout_s,
            )
            event_name = "skill.completed" if result.ok else "skill.failed"
            await self._emit(event_name, turn_id, name, "ok" if result.ok else "error")
            return result
        except asyncio.TimeoutError:
            logger.warning("Skill %s timed out after %.1fs", name, skill.timeout_s)
            await self._emit("skill.failed", turn_id, name, "timeout")
            return SkillResult(
                ok=False, error=f"Skill '{name}' timed out after {skill.timeout_s}s."
            )
        except Exception as exc:
            logger.exception("Skill %s raised an unexpected error", name)
            await self._emit("skill.failed", turn_id, name, type(exc).__name__)
            return SkillResult(
                ok=False, error=f"Skill '{name}' failed: {type(exc).__name__}"
            )

    async def _emit(
        self, event_name: str, turn_id: str | None, skill_name: str, status: str
    ) -> None:
        await self._bus.publish(
            Event(
                name=event_name,
                turn_id=turn_id,
                payload={"skill": skill_name, "status": status},
            )
        )
