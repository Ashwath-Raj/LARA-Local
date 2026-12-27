from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.app.adapters.gemini import GeminiDeveloperAdapter
from backend.app.adapters.model_base import ModelProviderError
from backend.app.adapters.model_manager import get_model_manager
from backend.app.adapters.ollama import OllamaAdapter
from backend.app.core.dependencies import get_current_principal
from backend.app.core.errors import LARAError, ValidationError
from backend.app.domain.models import Principal

router = APIRouter(prefix="/models", tags=["models"])
model_manager = get_model_manager()


class ProviderSelectRequest(BaseModel):
    provider: str


class ModelCheckRequest(BaseModel):
    provider: Optional[str] = None


@router.get("")
def list_models(principal: Principal = Depends(get_current_principal)) -> Dict[str, Any]:
    _ = principal
    return model_manager.get_provider_info()


@router.get("/status")
async def get_models_status(principal: Principal = Depends(get_current_principal)) -> Dict[str, Any]:
    _ = principal
    return await model_manager.get_status(check_gemini_live=False)


@router.post("/check")
async def check_model_connection(
    req: ModelCheckRequest,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    _ = principal
    target = req.provider or model_manager.get_active_provider()
    if target == "ollama":
        return await OllamaAdapter().health_check()
    if target == "gemini":
        return await GeminiDeveloperAdapter().health_check(live_test=True)
    raise ValidationError(f"Unsupported provider '{target}'")


@router.post("/provider")
def select_provider(
    req: ProviderSelectRequest,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    try:
        return model_manager.set_active_provider(req.provider, principal)
    except ModelProviderError as exc:
        raise LARAError(message=str(exc), code=exc.code, status_code=400) from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
