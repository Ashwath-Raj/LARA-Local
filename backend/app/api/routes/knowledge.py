from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from pydantic import BaseModel, Field

from backend.app.core.dependencies import get_current_principal
from backend.app.domain.models import ClassificationLevel, PolicyDecisionEnum, Principal
from backend.app.repositories.base import get_repository
from backend.app.services.ingestion import DocumentIngestionService
from backend.app.services.policy import PolicyEngine
from backend.app.services.retrieval import DeterministicKnowledgeRetrievalEngine

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
repo = get_repository()
policy_engine = PolicyEngine(repo)
ingestion_service = DocumentIngestionService(repo=repo, policy=policy_engine)
retrieval_engine = DeterministicKnowledgeRetrievalEngine(repo=repo, policy_engine=policy_engine)


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    max_results: int = Field(default=8, ge=1, le=25)
    purpose: str = Field(default="knowledge_search")


@router.get("/sources")
def list_knowledge_sources(principal: Principal = Depends(get_current_principal)) -> List[Dict[str, Any]]:
    sources = retrieval_engine.list_sources(principal.tenant_id)
    permitted: List[Dict[str, Any]] = []
    for src in sources:
        decision = policy_engine.evaluate(
            principal=principal,
            action="source.read",
            resource_id=src["source_id"],
            purpose="knowledge_inspection",
        )
        if decision.decision == PolicyDecisionEnum.ALLOW:
            permitted.append(src)
    return permitted


@router.post("/ingest", status_code=status.HTTP_201_CREATED)
async def ingest_document(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    classification: str = Form(default=ClassificationLevel.INTERNAL.value),
    revision: str = Form(default="1.0"),
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    content = await file.read()
    return ingestion_service.ingest_bytes(
        principal=principal,
        filename=file.filename or "document.txt",
        content_type=file.content_type or "application/octet-stream",
        content=content,
        title=title,
        classification=classification,
        revision=revision,
    )


@router.post("/search")
def search_knowledge(
    req: KnowledgeSearchRequest,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    res = retrieval_engine.retrieve(
        query=req.query,
        principal=principal,
        purpose=req.purpose,
        max_results=req.max_results,
    )
    return res.model_dump()
