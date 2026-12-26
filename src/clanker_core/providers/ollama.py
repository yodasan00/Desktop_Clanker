"""Local Ollama LLM provider adapter using httpx async streaming."""

from collections.abc import AsyncIterator
import json
import logging

import httpx

from clanker_core.providers.base import (
    LLMEvent,
    LLMEventType,
    LLMRequest,
    ProviderError,
    ProviderTimeoutError,
    TurnCancellationToken,
)

logger = logging.getLogger(__name__)


class OllamaLLMProvider:
    """Async streaming adapter for a local Ollama instance."""

    name = "ollama"
    is_cloud = False

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5:1.5b",
        timeout_s: float = 30.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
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
        """Stream response tokens from Ollama /api/chat."""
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
        timeout = httpx.Timeout(self._timeout_s)
        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(timeout=timeout)

        try:
            async with client.stream(
                "POST",
                f"{self._base_url}/api/chat",
                json=payload,
                timeout=timeout,
            ) as response:
                if response.status_code >= 400:
                    raise ProviderError(
                        f"Ollama returned HTTP {response.status_code}"
                    )

                async for line in response.aiter_lines():
                    if cancel_token and cancel_token.is_cancelled:
                        logger.debug(
                            "Ollama stream cancelled for turn %s", request.turn_id
                        )
                        return
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    if "error" in data:
                        raise ProviderError(f"Ollama error: {data['error']}")
                    message = data.get("message") or {}
                    for tc in message.get("tool_calls") or []:
                        fn = tc.get("function") or {}
                        args = fn.get("arguments") or {}
                        if isinstance(args, str):
                            try:
                                args = json.loads(args)
                            except json.JSONDecodeError:
                                args = {}
                        if fn.get("name"):
                            yield LLMEvent(
                                type=LLMEventType.TOOL_CALL,
                                turn_id=request.turn_id,
                                tool_name=fn["name"],
                                tool_arguments=args if isinstance(args, dict) else {},
                                provider_name=self.name,
                            )
                    content = message.get("content") or ""
                    if content:
                        yield LLMEvent(
                            type=LLMEventType.TOKEN,
                            turn_id=request.turn_id,
                            text_delta=content,
                            provider_name=self.name,
                        )
                    if data.get("done"):
                        break

            yield LLMEvent(
                type=LLMEventType.COMPLETED,
                turn_id=request.turn_id,
                provider_name=self.name,
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                f"Ollama request timed out after {self._timeout_s}s"
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Ollama HTTP error: {type(exc).__name__}") from exc
        finally:
            if owns_client:
                await client.aclose()

    async def health_check(self) -> bool:
        """Return True if Ollama responds on /api/tags."""
        timeout = httpx.Timeout(min(self._timeout_s, 3.0))
        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(timeout=timeout)
        try:
            resp = await client.get(f"{self._base_url}/api/tags", timeout=timeout)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False
        finally:
            if owns_client:
                await client.aclose()
