from datetime import datetime, timezone
from typing import Any, Dict, Optional

from backend.app.adapters.gemini import GeminiDeveloperAdapter
from backend.app.adapters.model_base import BaseModelAdapter, ModelUnavailableError
from backend.app.adapters.ollama import OllamaAdapter
from backend.app.core.config import settings
from backend.app.domain.models import Principal
from backend.app.repositories.base import BaseRepository, get_repository
from backend.app.services.audit import AuditService


class ModelManager:
    """
    Single provider-selection manager for LARA Chat and Agent Orchestration.

    Never silently falls back from Ollama to Gemini.
    Persists active provider selection in runtime_config.
    """

    def __init__(self, repo: Optional[BaseRepository] = None, audit_service: Optional[AuditService] = None):
        self.repo = repo or get_repository()
        self.audit = audit_service or AuditService(self.repo)

    def get_active_provider(self) -> str:
        cfg = self.repo.get("runtime_config", "model_provider")
        if cfg and cfg.get("provider") in ("ollama", "gemini"):
            if cfg["provider"] == "gemini" and not settings.is_gemini_configured():
                return "ollama"
            return cfg["provider"]
        return settings.LLM_PROVIDER if settings.LLM_PROVIDER in ("ollama", "gemini") else "ollama"

    def set_active_provider(self, provider: str, principal: Principal) -> Dict[str, Any]:
        if provider not in ("ollama", "gemini"):
            raise ValueError(f"Unsupported model provider: '{provider}'")
        if provider == "gemini" and not settings.is_gemini_configured():
            raise ModelUnavailableError(
                "Cannot select Gemini: GEMINI_API_KEY is not configured in .env.",
                provider="gemini",
                code="GEMINI_NOT_CONFIGURED",
            )

        now = datetime.now(timezone.utc).isoformat()
        self.repo.set(
            "runtime_config",
            "model_provider",
            {
                "provider": provider,
                "ollama_model": settings.OLLAMA_MODEL,
                "gemini_model": settings.GEMINI_MODEL,
                "updated_at": now,
                "updated_by": principal.principal_id,
            },
        )
        self.audit.record_event(
            event_type="MODEL_PROVIDER_CHANGED",
            principal_id=principal.principal_id,
            tenant_id=principal.tenant_id,
            action="model.provider.select",
            resource_id=f"provider:{provider}",
            details={
                "provider": provider,
                "model": settings.OLLAMA_MODEL if provider == "ollama" else settings.GEMINI_MODEL,
                "is_local": provider == "ollama",
            },
        )
        return self.get_provider_info(provider)

    def get_provider_info(self, provider: Optional[str] = None) -> Dict[str, Any]:
        active = provider or self.get_active_provider()
        return {
            "active_provider": active,
            "active_model": settings.OLLAMA_MODEL if active == "ollama" else settings.GEMINI_MODEL,
            "is_local": active == "ollama",
            "providers": [
                {
                    "id": "ollama",
                    "label": f"Local Ollama — {settings.OLLAMA_MODEL}",
                    "model": settings.OLLAMA_MODEL,
                    "is_local": True,
                    "configured": True,
                    "base_url": settings.OLLAMA_BASE_URL,
                },
                {
                    "id": "gemini",
                    "label": f"Gemini API (External) — {settings.GEMINI_MODEL}",
                    "model": settings.GEMINI_MODEL,
                    "is_local": False,
                    "configured": settings.is_gemini_configured(),
                },
            ],
        }

    def get_adapter(self, provider: Optional[str] = None) -> BaseModelAdapter:
        import os

        if os.environ.get("LARA_MODEL_MODE") == "mock":
            from backend.app.adapters.vertex_ai import MockVertexAIAdapter
            return MockVertexAIAdapter()  # type: ignore[return-value]
        chosen = provider or self.get_active_provider()
        if chosen == "gemini":
            return GeminiDeveloperAdapter()
        return OllamaAdapter()

    async def get_status(self, check_gemini_live: bool = False) -> Dict[str, Any]:
        ollama = OllamaAdapter()
        gemini = GeminiDeveloperAdapter()
        ollama_status = await ollama.health_check()
        gemini_status = await gemini.health_check(live_test=check_gemini_live)
        info = self.get_provider_info()
        return {
            **info,
            "ollama": ollama_status,
            "gemini": gemini_status,
        }


_manager_instance: Optional[ModelManager] = None


def get_model_manager() -> ModelManager:
    global _manager_instance
    if _manager_instance is None:
        _manager_instance = ModelManager()
    return _manager_instance
