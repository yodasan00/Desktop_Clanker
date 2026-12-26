"""Bounded mood state transitions and decay logic."""

from clanker_core.personality.models import CharacterResponse, MoodLabel, MoodState


class MoodManager:
    """Maintains Clanker's emotional state with bounded transitions and decay."""

    def __init__(
        self,
        initial_state: MoodState | None = None,
        max_intensity_step: float = 0.25,
        decay_rate: float = 0.1,
    ) -> None:
        self._state = initial_state or MoodState()
        self._max_step = max_intensity_step
        self._decay_rate = decay_rate

    @property
    def state(self) -> MoodState:
        return self._state

    def apply_response(self, response: CharacterResponse) -> tuple[MoodState, bool]:
        """Update mood from *response* with bounded intensity step.

        Returns (new_state, changed) where *changed* is True if the mood label changed.
        """
        prev_mood = self._state.mood
        target_intensity = max(0.0, min(1.0, response.intensity))
        delta = target_intensity - self._state.intensity
        clamped_delta = max(-self._max_step, min(self._max_step, delta))
        new_intensity = round(
            max(0.0, min(1.0, self._state.intensity + clamped_delta)), 3
        )

        # Avoid flipping mood label on very low intensity suggestions
        new_mood = (
            response.emotion if target_intensity >= 0.2 else self._state.mood
        )

        self._state = self._state.model_copy(
            update={"mood": new_mood, "intensity": new_intensity}
        )
        return self._state, (new_mood != prev_mood)

    def decay(self) -> MoodState:
        """Gradually decay intensity toward baseline neutral."""
        new_intensity = round(max(0.2, self._state.intensity - self._decay_rate), 3)
        new_mood = (
            MoodLabel.NEUTRAL if new_intensity <= 0.25 else self._state.mood
        )
        self._state = self._state.model_copy(
            update={"mood": new_mood, "intensity": new_intensity}
        )
        return self._state
