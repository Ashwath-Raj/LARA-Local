from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from backend.app.adapters.model_base import ModelProviderError
from backend.app.core.dependencies import get_current_principal
from backend.app.core.errors import LARAError
from backend.app.domain.models import Principal
from backend.app.services.chat import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])
chat_service = ChatService()


class ChatSessionCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    provider: Optional[str] = Field(default=None)


class ChatSessionPatch(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    provider: Optional[str] = Field(default=None)


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    provider: Optional[str] = Field(default=None)
    use_rag: bool = Field(default=True)


@router.get("/sessions")
def list_sessions(principal: Principal = Depends(get_current_principal)) -> List[Dict[str, Any]]:
    return chat_service.list_sessions(principal)


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    req: ChatSessionCreate,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    return chat_service.create_session(principal, title=req.title, provider=req.provider)


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    sess = chat_service.get_session(session_id, principal)
    messages = chat_service.list_messages(session_id, principal)
    return {**sess, "messages": messages}


@router.patch("/sessions/{session_id}")
def update_session(
    session_id: str,
    req: ChatSessionPatch,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    return chat_service.update_session(session_id, principal, title=req.title, provider=req.provider)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: str,
    principal: Principal = Depends(get_current_principal),
) -> None:
    chat_service.delete_session(session_id, principal)
    return None


@router.get("/sessions/{session_id}/messages")
def list_messages(
    session_id: str,
    principal: Principal = Depends(get_current_principal),
) -> List[Dict[str, Any]]:
    return chat_service.list_messages(session_id, principal)


@router.post("/sessions/{session_id}/messages")
async def send_message(
    session_id: str,
    req: ChatMessageCreate,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    try:
        return await chat_service.send_message(
            session_id=session_id,
            principal=principal,
            content=req.content,
            provider=req.provider,
            use_rag=req.use_rag,
        )
    except ModelProviderError as exc:
        raise LARAError(
            message=str(exc),
            code=exc.code,
            status_code=503,
        ) from exc
