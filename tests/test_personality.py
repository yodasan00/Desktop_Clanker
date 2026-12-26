"""Tests for personality profile, CharacterResponse parser, and MoodManager."""

from clanker_core.personality.models import (
    CharacterProfile,
    CharacterResponse,
    MoodLabel,
    MoodState,
    parse_character_response,
)
from clanker_core.personality.mood import MoodManager


def test_parse_character_response_valid_and_fenced_json() -> None:
    raw = '```json\n{"text": "Oh, lovely.", "emotion": "amused", "intensity": 0.7, "delivery": "dry_sarcasm", "expression": "smirk"}\n```'
    parsed = parse_character_response(raw)
    assert parsed.text == "Oh, lovely."
    assert parsed.emotion == MoodLabel.AMUSED
    assert parsed.intensity == 0.7
    assert parsed.expression == "smirk"


def test_parse_character_response_malformed_falls_back_safely() -> None:
    raw = "{not valid json, just plain text"
    parsed = parse_character_response(raw)
    assert parsed.text == raw
    assert parsed.emotion == MoodLabel.NEUTRAL
    assert parsed.intensity == 0.3
    assert parsed.expression == "idle"


def test_mood_manager_bounded_step_and_decay() -> None:
    mgr = MoodManager(initial_state=MoodState(mood=MoodLabel.NEUTRAL, intensity=0.3), max_intensity_step=0.2)
    resp = CharacterResponse(text="Wow!", emotion=MoodLabel.EXCITED, intensity=1.0)
    state, changed = mgr.apply_response(resp)
    assert changed is True
    assert state.mood == MoodLabel.EXCITED
    # Bounded step: 0.3 + 0.2 = 0.5, not 1.0
    assert state.intensity == 0.5

    decayed = mgr.decay()
    assert decayed.intensity == 0.4


def test_character_profile_builds_prompt_with_mood_and_memories() -> None:
    profile = CharacterProfile()
    prompt = profile.build_system_prompt(
        mood=MoodState(mood=MoodLabel.CURIOUS, intensity=0.5),
        memories=["User likes espresso"],
        structured_output=True,
    )
    assert "Clanker" in prompt
    assert "curious" in prompt
    assert "User likes espresso" in prompt
    assert "JSON" in prompt
