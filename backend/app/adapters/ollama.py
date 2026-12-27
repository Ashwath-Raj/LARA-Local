import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

import httpx

from backend.app.adapters.model_base import (
    BaseModelAdapter,
    ModelResponse,
    ModelResponseError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from backend.app.core.config import settings

logger = logging.getLogger(__name__)


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object, got {type(parsed).__name__}")
    return parsed


class OllamaAdapter(BaseModelAdapter):
    """Local Ollama adapter communicating with http://127.0.0.1:11434/api/chat."""

    provider_name = "ollama"
    is_local = True

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ):
        self.base_url = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")
        self.model = model or settings.OLLAMA_MODEL
        self.timeout_seconds = timeout_seconds or settings.OLLAMA_TIMEOUT_SECONDS

    def _build_messages(
        self, messages: List[Dict[str, str]], system_prompt: Optional[str] = None
    ) -> List[Dict[str, str]]:
        built: List[Dict[str, str]] = []
        if system_prompt:
            built.append({"role": "system", "content": system_prompt})
        for m in messages:
            role = m.get("role", "user")
            content = m.get("content", "")
            if content:
                built.append({"role": role, "content": content})
        return built

    async def _post_chat(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        timeout = httpx.Timeout(self.timeout_seconds, connect=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=payload)
        except asyncio.CancelledError:
            raise
        except httpx.ConnectError as exc:
            raise ModelUnavailableError(
                "Ollama server is not reachable at "
                f"{self.base_url}. Start it with: ollama serve",
                provider="ollama",
                code="OLLAMA_NOT_RUNNING",
            ) from exc
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError(
                f"Ollama request timed out after {self.timeout_seconds}s for model '{self.model}'.",
                provider="ollama",
                code="OLLAMA_TIMEOUT",
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelUnavailableError(
                f"Ollama HTTP error: {exc}",
                provider="ollama",
                code="OLLAMA_HTTP_ERROR",
            ) from exc

        if resp.status_code == 404:
            raise ModelUnavailableError(
                f"Ollama model '{self.model}' is not installed. Run: ollama pull {self.model}",
                provider="ollama",
                code="OLLAMA_MODEL_MISSING",
            )
        if resp.status_code >= 400:
            detail = resp.text[:300]
            if "context" in detail.lower() or "length" in detail.lower():
                raise ModelResponseError(
                    f"Ollama context length error: {detail}",
                    provider="ollama",
                    code="OLLAMA_CONTEXT_LENGTH",
                )
            raise ModelResponseError(
                f"Ollama returned HTTP {resp.status_code}: {detail}",
                provider="ollama",
                code="OLLAMA_BAD_STATUS",
            )

        try:
            return resp.json()
        except ValueError as exc:
            raise ModelResponseError(
                "Ollama returned invalid JSON response.",
                provider="ollama",
                code="OLLAMA_INVALID_JSON",
            ) from exc

    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> ModelResponse:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": self._build_messages(messages, system_prompt),
            "stream": False,
        }
        if "options" in kwargs and isinstance(kwargs["options"], dict):
            payload["options"] = kwargs["options"]

        data = await self._post_chat(payload)
        content = (data.get("message") or {}).get("content", "")
        if not content or not content.strip():
            raise ModelResponseError(
                f"Ollama model '{self.model}' returned an empty response.",
                provider="ollama",
                code="OLLAMA_EMPTY_RESPONSE",
            )
        return ModelResponse(
            provider="ollama",
            model=self.model,
            content=content.strip(),
            is_local=True,
            usage={
                "prompt_eval_count": data.get("prompt_eval_count"),
                "eval_count": data.get("eval_count"),
                "total_duration": data.get("total_duration"),
            },
        )

    async def generate_structured(
        self,
        messages: List[Dict[str, str]],
        schema: Dict[str, Any],
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        built = self._build_messages(messages, system_prompt)
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": built,
            "stream": False,
            "format": schema,
        }

        last_error: Optional[Exception] = None
        for attempt in range(2):
            data = await self._post_chat(payload)
            raw_content = (data.get("message") or {}).get("content", "")
            if not raw_content or not raw_content.strip():
                last_error = ModelResponseError(
                    f"Ollama model '{self.model}' returned an empty structured response.",
                    provider="ollama",
                    code="OLLAMA_EMPTY_RESPONSE",
                )
            else:
                try:
                    return _extract_json_object(raw_content)
                except (ValueError, json.JSONDecodeError) as exc:
                    last_error = ModelResponseError(
                        f"Malformed JSON from Ollama model '{self.model}': {exc}",
                        provider="ollama",
                        code="OLLAMA_MALFORMED_JSON",
                    )

            if attempt == 0:
                payload["messages"] = built + [
                    {"role": "assistant", "content": raw_content or ""},
                    {
                        "role": "user",
                        "content": (
                            "Your previous response was not valid JSON matching the required schema. "
                            "Return ONLY a valid JSON object matching the schema with no markdown fences."
                        ),
                    },
                ]

        raise last_error  # type: ignore[misc]

    async def list_models(self) -> List[str]:
        timeout = httpx.Timeout(5.0, connect=3.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except Exception as exc:
            raise ModelUnavailableError(
                f"Cannot list Ollama models at {self.base_url}: {exc}",
                provider="ollama",
                code="OLLAMA_NOT_RUNNING",
            ) from exc

    async def health_check(self) -> Dict[str, Any]:
        try:
            models = await self.list_models()
            model_present = self.model in models
            return {
                "provider": "ollama",
                "is_local": True,
                "server_reachable": True,
                "configured_model": self.model,
                "model_available": model_present,
                "installed_models": models,
                "status": "ready" if model_present else "model_missing",
                "error": None
                if model_present
                else f"Configured model '{self.model}' not found in Ollama. Installed: {', '.join(models) or 'none'}",
            }
        except ModelUnavailableError as exc:
            return {
                "provider": "ollama",
                "is_local": True,
                "server_reachable": False,
                "configured_model": self.model,
                "model_available": False,
                "installed_models": [],
                "status": "disconnected",
                "error": str(exc),
            }
