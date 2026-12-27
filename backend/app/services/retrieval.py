import json
import math
import re
import uuid
from abc import ABC, abstractmethod
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from backend.app.core.config import settings
from backend.app.domain.models import ClassificationLevel, PolicyDecisionEnum, Principal
from backend.app.repositories.base import BaseRepository, get_repository
from backend.app.services.audit import AuditService
from backend.app.services.policy import PolicyEngine

ROOT = Path(__file__).resolve().parents[3]
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _tokenize(text: str) -> List[str]:
    return _TOKEN_RE.findall(text.lower())


class EvidenceItem(BaseModel):
    evidence_id: str
    source_id: str
    source_title: str
    source_revision: str
    classification: str
    content: str
    location: Optional[str] = None
    relevance_score: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    retrieved_at: str
    provenance: Dict[str, Any] = Field(default_factory=dict)


class RetrievalResult(BaseModel):
    task_id: Optional[str] = None
    query: str
    principal_id: str
    tenant_id: str
    permitted_sources: List[str]
    excluded_sources: List[Dict[str, str]]
    evidence: List[EvidenceItem]
    ranking_explanation: Dict[str, Any]
    retrieved_at: str


class BaseRetrievalEngine(ABC):
    @abstractmethod
    def retrieve(
        self,
        query: str,
        principal: Principal,
        task_id: Optional[str] = None,
        purpose: str = "incident_investigation",
        max_results: int = 10,
    ) -> RetrievalResult:
        pass


class DeterministicKnowledgeRetrievalEngine(BaseRetrievalEngine):
    """
    Permission-aware BM25 Knowledge Retrieval Engine backed by local JSON collections.
    """

    def __init__(
        self,
        repo: Optional[BaseRepository] = None,
        policy_engine: Optional[PolicyEngine] = None,
        audit_service: Optional[AuditService] = None,
    ):
        self.repo = repo or get_repository()
        self.policy = policy_engine or PolicyEngine(self.repo)
        self.audit = audit_service or AuditService(self.repo)
        self._ensure_seed_loaded()

    def _ensure_seed_loaded(self) -> None:
        """Populate knowledge_sources/chunks from seed datasets only if empty (e.g. InMemoryRepository tests)."""
        if self.repo.count("knowledge_sources") > 0:
            return
        from scripts.seed_local import _build_seed_knowledge

        now = datetime.now(timezone.utc).isoformat()
        sources, chunks = _build_seed_knowledge(now)
        for src in sources:
            self.repo.set("knowledge_sources", src["source_id"], src)
        for chk in chunks:
            self.repo.set("knowledge_chunks", chk["chunk_id"], chk)

    def register_source(self, metadata: Dict[str, Any]) -> None:
        sid = metadata["source_id"]
        self.repo.set("knowledge_sources", sid, dict(metadata))

    def update_source_status(self, source_id: str, status: str) -> None:
        existing = self.repo.get("knowledge_sources", source_id)
        if existing:
            self.repo.update("knowledge_sources", source_id, {"status": status})
        # Also sync chunk status
        for chk in self.repo.list("knowledge_chunks", {"source_id": source_id}):
            self.repo.update("knowledge_chunks", chk["chunk_id"], {"status": status})

    def get_source(self, source_id: str) -> Optional[Dict[str, Any]]:
        return self.repo.get("knowledge_sources", source_id)

    def list_sources(self, tenant_id: str) -> List[Dict[str, Any]]:
        return self.repo.list_by_tenant("knowledge_sources", tenant_id)

    def _bm25_scores(self, query_tokens: List[str], docs_tokens: List[List[str]]) -> List[float]:
        n_docs = len(docs_tokens)
        if n_docs == 0 or not query_tokens:
            return [0.0] * n_docs

        avg_dl = sum(len(d) for d in docs_tokens) / max(1, n_docs)
        df: Counter[str] = Counter()
        for dt in docs_tokens:
            df.update(set(dt))

        k1 = 1.5
        b = 0.75
        q_set = set(query_tokens)
        raw_scores: List[float] = []

        for dt in docs_tokens:
            dl = len(dt)
            tf = Counter(dt)
            score = 0.0
            for term in q_set:
                if term not in tf:
                    continue
                idf = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
                freq = tf[term]
                denom = freq + k1 * (1.0 - b + b * (dl / max(1.0, avg_dl)))
                score += idf * ((freq * (k1 + 1.0)) / max(1e-9, denom))
            raw_scores.append(score)

        max_score = max(raw_scores) if raw_scores else 0.0
        if max_score <= 0.0:
            return [0.0] * n_docs
        return [min(1.0, round(s / max_score, 4)) for s in raw_scores]

    def retrieve(
        self,
        query: str,
        principal: Principal,
        task_id: Optional[str] = None,
        purpose: str = "incident_investigation",
        max_results: int = 8,
    ) -> RetrievalResult:
        if not principal or not principal.principal_id:
            from backend.app.core.errors import AuthenticationError

            raise AuthenticationError("Cannot retrieve evidence without authenticated principal identity")

        now = datetime.now(timezone.utc).isoformat()
        q_lower = query.lower()
        q_tokens = _tokenize(query)

        sources = self.repo.list_by_tenant("knowledge_sources", principal.tenant_id)
        permitted_sources: List[str] = []
        excluded_sources: List[Dict[str, str]] = []
        source_map: Dict[str, Dict[str, Any]] = {}

        for src in sources:
            sid = src["source_id"]
            source_map[sid] = src

            if src.get("status") == "OBSOLETE" and "obsolete" not in q_lower and "rev 2.1" not in q_lower:
                excluded_sources.append({"source_id": sid, "reason_code": "SOURCE_OBSOLETE"})
                continue

            if src.get("status") in ("UNAVAILABLE", "DEPRECATED"):
                excluded_sources.append({"source_id": sid, "reason_code": "SOURCE_UNAVAILABLE"})
                continue

            decision = self.policy.evaluate(
                principal=principal,
                action="source.read",
                resource_id=sid,
                purpose=purpose,
            )
            if decision.decision == PolicyDecisionEnum.ALLOW:
                permitted_sources.append(sid)
            else:
                excluded_sources.append({"source_id": sid, "reason_code": decision.reason_code})

        all_chunks = self.repo.list_by_tenant("knowledge_chunks", principal.tenant_id)
        permitted_set = set(permitted_sources)
        eligible_chunks = [c for c in all_chunks if c.get("source_id") in permitted_set]

        docs_tokens = [
            _tokenize(f"{c.get('source_title', '')} {c.get('location', '')} {c.get('content', '')}")
            for c in eligible_chunks
        ]
        bm25_norms = self._bm25_scores(q_tokens, docs_tokens)

        min_rel = settings.RAG_MIN_RELEVANCE
        candidates: List[EvidenceItem] = []

        for chunk, rel_score in zip(eligible_chunks, bm25_norms):
            if rel_score < min_rel:
                continue
            sid = chunk["source_id"]
            src = source_map.get(sid, {})
            trust = float(chunk.get("trust_score", src.get("trust_score", 0.90)))
            candidates.append(
                EvidenceItem(
                    evidence_id=f"evi_{uuid.uuid4().hex[:10]}",
                    source_id=sid,
                    source_title=chunk.get("source_title", src.get("title", sid)),
                    source_revision=str(chunk.get("source_revision", src.get("revision", "1.0"))),
                    classification=chunk.get("classification", src.get("classification", "INTERNAL")),
                    content=chunk["content"],
                    location=chunk.get("location"),
                    relevance_score=rel_score,
                    confidence=round(trust, 3),
                    retrieved_at=now,
                    provenance={
                        "tenant_id": principal.tenant_id,
                        "principal_id": principal.principal_id,
                        "chunk_id": chunk.get("chunk_id"),
                        "file_id": chunk.get("file_id"),
                        "page": chunk.get("page"),
                        "filename": chunk.get("filename"),
                    },
                )
            )

        candidates.sort(key=lambda ev: (0.70 * ev.relevance_score + 0.30 * ev.confidence), reverse=True)
        ranked = candidates[:max_results]

        self.audit.record_event(
            event_type="EVIDENCE_RETRIEVED",
            principal_id=principal.principal_id,
            task_id=task_id,
            action="highways.retrieve",
            policy_decision="ALLOW",
            reason_code="PERMITTED_EVIDENCE_RETRIEVAL",
            tenant_id=principal.tenant_id,
            details={
                "query": query,
                "permitted_source_count": len(permitted_sources),
                "excluded_source_count": len(excluded_sources),
                "evidence_count": len(ranked),
                "permitted_sources": permitted_sources,
                "excluded_sources": excluded_sources,
            },
        )

        return RetrievalResult(
            task_id=task_id,
            query=query,
            principal_id=principal.principal_id,
            tenant_id=principal.tenant_id,
            permitted_sources=permitted_sources,
            excluded_sources=excluded_sources,
            evidence=ranked,
            ranking_explanation={
                "ranking_algorithm": "bm25_lexical_plus_trust",
                "weights": {"relevance": 0.70, "confidence": 0.30},
                "min_relevance": min_rel,
                "total_candidates": len(candidates),
                "returned_candidates": len(ranked),
            },
            retrieved_at=now,
        )
