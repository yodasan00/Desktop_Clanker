"""Google Gemini LLM provider adapter using the official google-genai SDK."""

import asyncio
from collections.abc import AsyncIterator
import logging
from typing import Any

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


class GeminiLLMProvider:
    """Async streaming adapter for Google Gemini via google-genai."""

    name = "gemini"
    is_cloud = True

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        timeout_s: float = 15.0,
        client: Any | None = None,
        name: str = "gemini",
    ) -> None:
        self.name = name
        self._api_key = api_key
        self._model = model
        self._timeout_s = timeout_s
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from google import genai
        except ImportError as exc:
            raise ProviderError(
                "google-genai package is not installed. Install with `pip install .[cloud]`."
            ) from exc
        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _build_contents(self, request: LLMRequest) -> list[dict[str, Any]]:
        contents: list[dict[str, Any]] = []
        for msg in request.recent_context:
            role = "model" if msg.role == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": msg.content}]})
        contents.append({"role": "user", "parts": [{"text": request.user_text}]})
        return contents

    async def generate(
        self,
        request: LLMRequest,
        cancel_token: TurnCancellationToken | None = None,
    ) -> AsyncIterator[LLMEvent]:
        """Stream response tokens from Gemini."""
        client = self._get_client()
        contents = self._build_contents(request)

        try:
            from google.genai import types

            tools_cfg = None
            if request.available_tools:
                decls = [
                    types.FunctionDeclaration(
                        name=t["name"],
                        description=t.get("description", ""),
                        parameters_json_schema=t.get("parameters"),
                    )
                    for t in request.available_tools
                ]
                tools_cfg = [types.Tool(function_declarations=decls)]

            config: Any = types.GenerateContentConfig(
                system_instruction=request.system_prompt,
                tools=tools_cfg,
            )
        except ImportError:
            config = {"system_instruction": request.system_prompt}

        try:
            stream = await asyncio.wait_for(
                client.aio.models.generate_content_stream(
                    model=self._model,
                    contents=contents,
                    config=config,
                ),
                timeout=self._timeout_s,
            )

            async for chunk in stream:
                if cancel_token and cancel_token.is_cancelled:
                    logger.debug("Gemini stream cancelled for turn %s", request.turn_id)
                    return
                func_calls = getattr(chunk, "function_calls", None) or []
                for fc in func_calls:
                    yield LLMEvent(
                        type=LLMEventType.TOOL_CALL,
                        turn_id=request.turn_id,
                        tool_name=getattr(fc, "name", None),
                        tool_arguments=dict(getattr(fc, "args", None) or {}),
                        provider_name=self.name,
                    )
                text = ""
                if not func_calls:
                    text = getattr(chunk, "text", None) or ""
                if text:
                    yield LLMEvent(
                        type=LLMEventType.TOKEN,
                        turn_id=request.turn_id,
                        text_delta=text,
                        provider_name=self.name,
                    )

            yield LLMEvent(
                type=LLMEventType.COMPLETED,
                turn_id=request.turn_id,
                provider_name=self.name,
            )
        except asyncio.TimeoutError as exc:
            raise ProviderTimeoutError(
                f"Gemini request timed out after {self._timeout_s}s"
            ) from exc
        except Exception as exc:
            msg = str(exc)
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg.upper():
                raise ProviderRateLimitError("Gemini rate limit or quota exceeded") from exc
            raise ProviderError(f"Gemini request failed: {type(exc).__name__}") from exc

    async def health_check(self) -> bool:
        """Return True if an API key is present."""
        return bool(self._api_key and self._api_key.strip())
