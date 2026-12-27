from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ModelProviderError(RuntimeError):
    """Base error for model provider failures."""

    def __init__(self, message: str, provider: str, code: str = "MODEL_ERROR"):
        super().__init__(message)
        self.provider = provider
        self.code = code


class ModelUnavailableError(ModelProviderError):
    """Raised when the model server or configured model is unreachable/missing."""


class ModelTimeoutError(ModelProviderError):
    """Raised when inference exceeds the configured timeout."""


class ModelResponseError(ModelProviderError):
    """Raised when the model returns an empty or unparseable response."""


class ModelResponse(BaseModel):
    provider: str
    model: str
    content: str
    is_local: bool
    usage: Dict[str, Any] = Field(default_factory=dict)


class BaseModelAdapter(ABC):
    provider_name: str = "base"
    is_local: bool = True

    @abstractmethod
    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> ModelResponse:
        raise NotImplementedError

    @abstractmethod
    async def generate_structured(
        self,
        messages: List[Dict[str, str]],
        schema: Dict[str, Any],
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def health_check(self) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def list_models(self) -> List[str]:
        raise NotImplementedError
