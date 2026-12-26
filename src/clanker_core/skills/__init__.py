"""Extensible, schema-validated skill system."""

from clanker_core.skills.builtin import ClockArgs, ClockSkill, TimerArgs, TimerSkill
from clanker_core.skills.models import (
    ConfirmationHandler,
    PermissionLevel,
    Skill,
    SkillResult,
)
from clanker_core.skills.music import (
    MusicPlayer,
    MusicVolumeSkill,
    PlayMusicSkill,
    StopMusicSkill,
)
from clanker_core.skills.registry import SkillRegistry

__all__ = [
    "ClockArgs",
    "ClockSkill",
    "ConfirmationHandler",
    "MusicPlayer",
    "MusicVolumeSkill",
    "PermissionLevel",
    "PlayMusicSkill",
    "Skill",
    "SkillRegistry",
    "SkillResult",
    "StopMusicSkill",
    "TimerArgs",
    "TimerSkill",
]
