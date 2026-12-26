"""Initial harmless built-in skills (local clock and timer)."""

import asyncio
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.skills.models import PermissionLevel, SkillResult


class ClockArgs(BaseModel):
    """Arguments for ClockSkill."""

    model_config = ConfigDict(extra="forbid")
    utc: bool = False


class ClockSkill:
    """Returns the current local or UTC date and time."""

    name = "get_current_time"
    description = "Get the current local or UTC date and time."
    permission = PermissionLevel.READ_ONLY
    args_model = ClockArgs
    timeout_s = 2.0

    async def execute(self, args: ClockArgs) -> SkillResult:
        now = datetime.now(timezone.utc) if args.utc else datetime.now().astimezone()
        return SkillResult(
            ok=True,
            output={
                "iso": now.isoformat(timespec="seconds"),
                "readable": now.strftime("%A, %B %d, %Y at %H:%M:%S"),
            },
        )


class TimerArgs(BaseModel):
    """Arguments for TimerSkill."""

    model_config = ConfigDict(extra="forbid")
    seconds: float = Field(gt=0.0, le=86400.0)
    label: str = Field(default="timer", max_length=64)


class TimerSkill:
    """Schedules a bounded in-memory timer that publishes skill.timer_finished."""

    name = "set_timer"
    description = "Set a timer for a given number of seconds with an optional label."
    permission = PermissionLevel.READ_ONLY
    args_model = TimerArgs
    timeout_s = 2.0

    def __init__(self, event_bus: EventBus | None = None) -> None:
        self._bus = event_bus or EventBus()
        self._tasks: set[asyncio.Task[None]] = set()

    async def execute(self, args: TimerArgs) -> SkillResult:
        task = asyncio.create_task(self._run_timer(args.seconds, args.label))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return SkillResult(
            ok=True,
            output={"scheduled": True, "seconds": args.seconds, "label": args.label},
        )

    async def _run_timer(self, seconds: float, label: str) -> None:
        await asyncio.sleep(seconds)
        await self._bus.publish(
            Event(
                name="skill.timer_finished",
                payload={"label": label, "seconds": seconds},
            )
        )
