"""OpenRouter LLM provider adapter using httpx async SSE streaming."""

from collections.abc import AsyncIterator
import json
import logging

import httpx

from clanker_core.providers.base import (
    LLMEvent,
    LLMEventType,
    LLMRequest,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    TurnCancellationToken,
)

logger = logging.getLogger(__name__)


class OpenRouterLLMProvider:
    """Async streaming adapter for OpenRouter (/chat/completions SSE)."""

    name = "openrouter"
    is_cloud = True

    def __init__(
        self,
        api_key: str,
        model: str = "openrouter/auto",
        base_url: str = "https://openrouter.ai/api/v1",
        timeout_s: float = 20.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._external_client = http_client

    def _build_messages(self, request: LLMRequest) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = [
            {"role": "system", "content": request.system_prompt}
        ]
        for msg in request.recent_context:
            messages.append({"role": msg.role, "content": msg.content})
        messages.append({"role": "user", "content": request.user_text})
        return messages

    async def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        """Stream response tokens from OpenRouter chat completions."""
        payload: dict = {
            "model": self._model,
            "messages": self._build_messages(request),
            "stream": True,
        }
        if request.available_tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {}),
                    },
                }
                for t in request.available_tools
            ]
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "X-Title": "Clanker",
        }
        timeout = httpx.Timeout(self._timeout_s)
        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(timeout=timeout)

        try:
            async with client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=timeout,
            ) as response:
                if response.status_code == 429:
                    raise ProviderRateLimitError("OpenRouter rate limit exceeded")
                if response.status_code >= 400:
                    raise ProviderError(
                        f"OpenRouter returned HTTP {response.status_code}"
                    )

                pending_tools: dict[int, dict[str, str]] = {}

                async for line in response.aiter_lines():
                    if cancel_token and cancel_token.is_cancelled:
                        logger.debug(
                            "OpenRouter stream cancelled for turn %s", request.turn_id
                        )
                        return
                    stripped = line.strip()
                    if not stripped or stripped.startswith(":"):
                        continue
                    if not stripped.startswith("data:"):
                        continue
                    data_str = stripped[5:].strip()
                    if data_str == "[DONE]":
                        break
                    data = json.loads(data_str)
                    if "error" in data:
                        err = data["error"]
                        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                        raise ProviderError(f"OpenRouter error: {msg}")
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    for tc in delta.get("tool_calls") or []:
                        idx = int(tc.get("index", 0))
                        entry = pending_tools.setdefault(idx, {"name": "", "arguments": ""})
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            entry["name"] += fn["name"]
                        if fn.get("arguments"):
                            entry["arguments"] += fn["arguments"]
                    content = delta.get("content") or ""
                    if content:
                        yield LLMEvent(
                            type=LLMEventType.TOKEN,
                            turn_id=request.turn_id,
                            text_delta=content,
                            provider_name=self.name,
                        )

                for entry in pending_tools.values():
                    if entry["name"]:
                        try:
                            args = json.loads(entry["arguments"] or "{}")
                        except json.JSONDecodeError:
                            args = {}
                        yield LLMEvent(
                            type=LLMEventType.TOOL_CALL,
                            turn_id=request.turn_id,
                            tool_name=entry["name"],
                            tool_arguments=args if isinstance(args, dict) else {},
                            provider_name=self.name,
                        )

            yield LLMEvent(
                type=LLMEventType.COMPLETED,
                turn_id=request.turn_id,
                provider_name=self.name,
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"OpenRouter request timed out after {self._timeout_s}s"
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenRouter HTTP error: {type(exc).__name__}") from exc
        finally:
            if owns_client:
                await client.aclose()

    async def health_check(self) -> bool:
        """Return True if an API key is configured."""
        return bool(self._api_key and self._api_key.strip())
