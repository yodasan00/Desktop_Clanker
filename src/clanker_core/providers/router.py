"""AI provider router with privacy enforcement, circuit breaker, and bounded fallback."""

from collections.abc import AsyncIterator, Callable
import logging
import time

from clanker_core.config.settings import PrivacyMode, ProviderPreference
from clanker_core.providers.base import (
    LLMEvent,
    LLMProvider,
    LLMRequest,
    ProviderError,
    TurnCancellationToken,
)

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Tracks consecutive provider failures and opens for a bounded cooldown."""

    def __init__(
        self,
        threshold: int = 3,
        cooldown_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._threshold = threshold
        self._cooldown_s = cooldown_s
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None

    def is_open(self) -> bool:
        """Return True if the circuit is currently open and cooldown has not elapsed."""
        if self._opened_at is None:
            return False
        if (self._clock() - self._opened_at) >= self._cooldown_s:
            # Half-open: allow one probe
            self._opened_at = None
            self._failures = 0
            return False
        return True

    def record_success(self) -> None:
        """Reset failure count after a successful call."""
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        """Increment failure count and open circuit if threshold is reached."""
        self._failures += 1
        if self._failures >= self._threshold:
            self._opened_at = self._clock()


class AIRouter:
    """Selects primary/fallback LLM providers respecting privacy mode and health."""

    def __init__(
        self,
        cloud_provider: LLMProvider | None = None,
        local_provider: LLMProvider | None = None,
        preference: ProviderPreference = ProviderPreference.AUTO,
        circuit_threshold: int = 3,
        circuit_cooldown_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        cloud_providers: list[LLMProvider] | None = None,
    ) -> None:
        if cloud_providers is not None:
            self._cloud_providers = list(cloud_providers)
        elif cloud_provider is not None:
            self._cloud_providers = [cloud_provider]
        else:
            self._cloud_providers = []
        self._local = local_provider
        self._preference = preference
        self._breakers: dict[str, CircuitBreaker] = {}
        for provider in [*self._cloud_providers, local_provider]:
            if provider is not None:
                self._breakers[provider.name] = CircuitBreaker(
                    threshold=circuit_threshold,
                    cooldown_s=circuit_cooldown_s,
                    clock=clock,
                )

    @property
    def preference(self) -> ProviderPreference:
        return self._preference

    @preference.setter
    def preference(self, value: ProviderPreference) -> None:
        self._preference = value

    def _candidate_order(self, privacy_mode: PrivacyMode) -> list[LLMProvider]:
        """Return ordered providers (primary + bounded fallbacks) for *privacy_mode*."""
        allow_cloud = privacy_mode != PrivacyMode.STRICT_LOCAL

        if not allow_cloud or self._preference == ProviderPreference.OLLAMA:
            ordered: list[LLMProvider | None] = [self._local]
        elif self._preference == ProviderPreference.OPENROUTER:
            openrouter = [p for p in self._cloud_providers if p.name == "openrouter"]
            others = [p for p in self._cloud_providers if p.name != "openrouter"]
            ordered = [*openrouter, *others, self._local]
        else:  # AUTO or GEMINI: configured cloud order, then local
            ordered = [*self._cloud_providers, self._local]

        candidates: list[LLMProvider] = []
        for provider in ordered:
            if provider is None:
                continue
            if provider.is_cloud and not allow_cloud:
                continue
            breaker = self._breakers.get(provider.name)
            if breaker and breaker.is_open():
                logger.warning(
                    "Skipping provider %s (circuit breaker open)", provider.name
                )
                continue
            candidates.append(provider)
        return candidates

    async def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        """Route *request* to primary provider, with at most one bounded fallback."""
        candidates = self._candidate_order(request.privacy_mode)
        if not candidates:
            raise ProviderError(
                "No available LLM provider for the current privacy mode and health state."
            )

        last_error: ProviderError | None = None
        for idx, provider in enumerate(candidates):
            if cancel_token and cancel_token.is_cancelled:
                return
            emitted_tokens = False
            breaker = self._breakers[provider.name]
            logger.info(
                "Routing turn %s to provider=%s (attempt=%d)",
                request.turn_id,
                provider.name,
                idx + 1,
            )
            try:
                async for event in provider.generate(request, cancel_token=cancel_token):
                    if event.text_delta:
                        emitted_tokens = True
                    yield event
                breaker.record_success()
                return
            except ProviderError as exc:
                breaker.record_failure()
                last_error = exc
                logger.warning(
                    "Provider %s failed for turn %s: %s",
                    provider.name,
                    request.turn_id,
                    exc,
                )
                if emitted_tokens:
                    # Do not splice a second provider mid-utterance
                    raise

        if last_error is not None:
            raise last_error
