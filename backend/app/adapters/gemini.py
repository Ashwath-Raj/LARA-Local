import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

from backend.app.adapters.model_base import (
    BaseModelAdapter,
    ModelResponse,
    ModelResponseError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from backend.app.core.config import settings

logger = logging.getLogger(__name__)


class GeminiDeveloperAdapter(BaseModelAdapter):
    """Optional external Gemini Developer API adapter using the official google-genai SDK."""

    provider_name = "gemini"
    is_local = False

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        client: Optional[Any] = None,
    ):
        self._api_key = (api_key if api_key is not None else settings.GEMINI_API_KEY).strip()
        self.model = model or settings.GEMINI_MODEL
        self.timeout_seconds = timeout_seconds or settings.GEMINI_TIMEOUT_SECONDS
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key:
            raise ModelUnavailableError(
                "Gemini API key is not configured. Set GEMINI_API_KEY in .env to enable Gemini.",
                provider="gemini",
                code="GEMINI_NOT_CONFIGURED",
            )
        from google import genai

        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _format_contents(self, messages: List[Dict[str, str]]) -> Any:
        if len(messages) == 1 and messages[0].get("role") == "user":
            return messages[0].get("content", "")
        from google.genai import types

        contents = []
        for m in messages:
            role = "model" if m.get("role") == "assistant" else "user"
            text = m.get("content", "")
            if text:
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))
        return contents

    async def _call_generate(self, contents: Any, config: Any) -> str:
        client = self._get_client()
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=self.model,
                    contents=contents,
                    config=config,
                ),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise ModelTimeoutError(
                f"Gemini request timed out after {self.timeout_seconds}s.",
                provider="gemini",
                code="GEMINI_TIMEOUT",
            ) from exc
        except ModelUnavailableError:
            raise
        except Exception as exc:
            # Never include API keys in error messages or logs
            msg = str(exc)
            if self._api_key and self._api_key in msg:
                msg = msg.replace(self._api_key, "[REDACTED]")
            logger.error("Gemini Developer API call failed: %s", type(exc).__name__)
            raise ModelUnavailableError(
                f"Gemini Developer API error ({type(exc).__name__}): {msg[:200]}",
                provider="gemini",
                code="GEMINI_API_ERROR",
            ) from exc

        text = getattr(response, "text", None)
        if not text or not text.strip():
            raise ModelResponseError(
                f"Empty response received from Gemini model '{self.model}'.",
                provider="gemini",
                code="GEMINI_EMPTY_RESPONSE",
            )
        return text.strip()

    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> ModelResponse:
        from google.genai import types

        config_kwargs: Dict[str, Any] = {}
        if system_prompt:
            config_kwargs["system_instruction"] = system_prompt
        config = types.GenerateContentConfig(**config_kwargs)
        contents = self._format_contents(messages)
        text = await self._call_generate(contents, config)
        return ModelResponse(
            provider="gemini",
            model=self.model,
            content=text,
            is_local=False,
        )

    async def generate_structured(
        self,
        messages: List[Dict[str, str]],
        schema: Dict[str, Any],
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        from google.genai import types

        config_kwargs: Dict[str, Any] = {
            "response_mime_type": "application/json",
            "response_schema": schema,
        }
        if system_prompt:
            config_kwargs["system_instruction"] = system_prompt
        config = types.GenerateContentConfig(**config_kwargs)

        current_messages = list(messages)
        last_error: Optional[Exception] = None
        for attempt in range(2):
            contents = self._format_contents(current_messages)
            raw_text = await self._call_generate(contents, config)
            try:
                parsed = json.loads(raw_text)
                if not isinstance(parsed, dict):
                    raise ValueError(f"Expected JSON object, got {type(parsed).__name__}")
                return parsed
            except (ValueError, json.JSONDecodeError) as exc:
                last_error = ModelResponseError(
                    f"Malformed JSON from Gemini model '{self.model}': {exc}",
                    provider="gemini",
                    code="GEMINI_MALFORMED_JSON",
                )
                if attempt == 0:
                    current_messages = current_messages + [
                        {"role": "assistant", "content": raw_text},
                        {
                            "role": "user",
                            "content": "Return ONLY a valid JSON object matching the required schema.",
                        },
                    ]
        raise last_error  # type: ignore[misc]

    async def list_models(self) -> List[str]:
        return [self.model] if self._api_key else []

    async def health_check(self, live_test: bool = False) -> Dict[str, Any]:
        configured = bool(self._api_key)
        if not configured:
            return {
                "provider": "gemini",
                "is_local": False,
                "configured": False,
                "configured_model": self.model,
                "status": "not_configured",
                "error": "GEMINI_API_KEY is not set in .env",
            }
        if not live_test:
            return {
                "provider": "gemini",
                "is_local": False,
                "configured": True,
                "configured_model": self.model,
                "status": "configured",
                "error": None,
            }
        try:
            resp = await self.generate_text([{"role": "user", "content": "Reply with OK"}])
            return {
                "provider": "gemini",
                "is_local": False,
                "configured": True,
                "configured_model": self.model,
                "status": "ready",
                "sample": resp.content[:32],
                "error": None,
            }
        except Exception as exc:
            return {
                "provider": "gemini",
                "is_local": False,
                "configured": True,
                "configured_model": self.model,
                "status": "error",
                "error": str(exc),
            }
