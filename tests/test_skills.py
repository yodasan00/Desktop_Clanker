"""Tests for M5 SkillRegistry, schema validation, permissions, timeouts, and built-ins."""

import asyncio
from collections.abc import AsyncIterator

from pydantic import BaseModel, ConfigDict

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.config.settings import PrivacyMode, ProviderPreference
from clanker_core.orchestrator.conversation import ConversationOrchestrator
from clanker_core.providers.base import LLMEvent, LLMEventType, LLMRequest, TurnCancellationToken
from clanker_core.providers.router import AIRouter
from clanker_core.skills.builtin import ClockSkill, TimerSkill
from clanker_core.skills.models import PermissionLevel, SkillResult
from clanker_core.skills.registry import SkillRegistry


class _EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ConfirmSkill:
    name = "wipe_cache"
    description = "Requires confirmation."
    permission = PermissionLevel.CONFIRM_REQUIRED
    args_model = _EmptyArgs
    timeout_s = 2.0

    async def execute(self, args: _EmptyArgs) -> SkillResult:
        _ = args
        return SkillResult(ok=True, output="wiped")


class _BlockedSkill:
    name = "raw_shell"
    description = "Blocked."
    permission = PermissionLevel.BLOCKED
    args_model = _EmptyArgs
    timeout_s = 1.0

    async def execute(self, args: _EmptyArgs) -> SkillResult:
        _ = args
        return SkillResult(ok=True)


class _SlowSkill:
    name = "slow_op"
    description = "Times out."
    permission = PermissionLevel.READ_ONLY
    args_model = _EmptyArgs
    timeout_s = 0.05

    async def execute(self, args: _EmptyArgs) -> SkillResult:
        _ = args
        await asyncio.sleep(0.5)
        return SkillResult(ok=True)


async def test_registry_rejects_unknown_invalid_and_blocked() -> None:
    registry = SkillRegistry()
    registry.register(ClockSkill())
    registry.register(_BlockedSkill())

    unknown = await registry.execute("nonexistent", {})
    assert unknown.ok is False
    assert "Unknown" in (unknown.error or "")

    invalid = await registry.execute("get_current_time", {"extra_field": 123})
    assert invalid.ok is False
    assert "Invalid arguments" in (invalid.error or "")

    blocked = await registry.execute("raw_shell", {})
    assert blocked.ok is False
    assert "blocked" in (blocked.error or "").lower()
    assert all(s["name"] != "raw_shell" for s in registry.list_schemas())


async def test_registry_confirmation_flow() -> None:
    registry = SkillRegistry()
    registry.register(_ConfirmSkill())

    no_handler = await registry.execute("wipe_cache", {})
    assert no_handler.ok is False
    assert no_handler.requires_confirmation is True

    async def deny(_name: str, _args: dict) -> bool:
        return False

    denied = await registry.execute("wipe_cache", {}, confirm=deny)
    assert denied.ok is False
    assert denied.requires_confirmation is True

    async def approve(_name: str, _args: dict) -> bool:
        return True

    approved = await registry.execute("wipe_cache", {}, confirm=approve)
    assert approved.ok is True
    assert approved.output == "wiped"


async def test_registry_handles_timeout_and_builtin_clock_timer() -> None:
    bus = EventBus()
    events: list[str] = []

    async def on_ev(ev: Event) -> None:
        events.append(ev.name)

    bus.subscribe("*", on_ev)

    registry = SkillRegistry(event_bus=bus)
    registry.register(_SlowSkill())
    registry.register(ClockSkill())
    registry.register(TimerSkill(event_bus=bus))

    timed_out = await registry.execute("slow_op", {}, turn_id="t1")
    assert timed_out.ok is False
    assert "timed out" in (timed_out.error or "")
    assert "skill.failed" in events

    clock_res = await registry.execute("get_current_time", {"utc": True})
    assert clock_res.ok is True
    assert "iso" in clock_res.output

    timer_res = await registry.execute("set_timer", {"seconds": 0.05, "label": "tea"})
    assert timer_res.ok is True
    await asyncio.sleep(0.1)
    assert "skill.timer_finished" in events


class _ToolCallingProvider:
    name = "stub_tool"
    is_cloud = False

    async def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        _ = cancel_token
        yield LLMEvent(
            type=LLMEventType.TOOL_CALL,
            turn_id=request.turn_id,
            tool_name="get_current_time",
            tool_arguments={"utc": False},
            provider_name=self.name,
        )
        yield LLMEvent(
            type=LLMEventType.TOKEN,
            turn_id=request.turn_id,
            text_delta="Checked the clock.",
            provider_name=self.name,
        )
        yield LLMEvent(
            type=LLMEventType.COMPLETED,
            turn_id=request.turn_id,
            provider_name=self.name,
        )

    async def health_check(self) -> bool:
        return True


async def test_orchestrator_executes_tool_call_via_skill_registry() -> None:
    bus = EventBus()
    registry = SkillRegistry(event_bus=bus)
    registry.register(ClockSkill())

    router = AIRouter(local_provider=_ToolCallingProvider(), preference=ProviderPreference.OLLAMA)
    orch = ConversationOrchestrator(
        router=router,
        event_bus=bus,
        privacy_mode=PrivacyMode.STRICT_LOCAL,
        skill_registry=registry,
    )

    _ = [e async for e in orch.handle_user_message("What time is it?")]
    assert len(orch._last_skill_results) == 1
    assert orch._last_skill_results[0].ok is True
    assert "iso" in orch._last_skill_results[0].output
