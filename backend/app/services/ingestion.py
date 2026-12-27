import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.app.adapters.storage import BaseStorageAdapter, get_storage_adapter
from backend.app.core.config import settings
from backend.app.core.errors import PolicyDeniedError, ValidationError
from backend.app.domain.models import ClassificationLevel, PolicyDecisionEnum, Principal
from backend.app.repositories.base import BaseRepository, get_repository
from backend.app.services.audit import AuditService
from backend.app.services.policy import PolicyEngine

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".markdown", ".json"}
ALLOWED_MIME_BY_EXT = {
    ".pdf": {"application/pdf"},
    ".txt": {"text/plain", "application/octet-stream"},
    ".md": {"text/markdown", "text/plain", "application/octet-stream"},
    ".markdown": {"text/markdown", "text/plain", "application/octet-stream"},
    ".json": {"application/json", "text/plain", "application/octet-stream"},
}


def chunk_text(text: str, chunk_size: int = 700, overlap: int = 100) -> List[str]:
    cleaned = re.sub(r"\r\n?", "\n", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]
    chunks: List[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        if end < len(cleaned):
            # Try to break at a natural whitespace boundary
            ws = cleaned.rfind(" ", start + chunk_size // 2, end)
            if ws > start:
                end = ws
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start = max(0, end - overlap)
    return chunks


class DocumentIngestionService:
    """Handles local document upload, validation, text extraction, chunking, and indexing."""

    def __init__(
        self,
        repo: Optional[BaseRepository] = None,
        storage: Optional[BaseStorageAdapter] = None,
        policy: Optional[PolicyEngine] = None,
        audit: Optional[AuditService] = None,
    ):
        self.repo = repo or get_repository()
        self.storage = storage or get_storage_adapter()
        self.policy = policy or PolicyEngine(self.repo)
        self.audit = audit or AuditService(self.repo)

    def _extract_pages(self, content: bytes, ext: str, filename: str) -> List[Tuple[Optional[int], str]]:
        if ext == ".pdf":
            import fitz  # PyMuPDF

            pages: List[Tuple[Optional[int], str]] = []
            try:
                doc = fitz.open(stream=content, filetype="pdf")
                try:
                    for idx, page in enumerate(doc, start=1):
                        text = page.get_text("text") or ""
                        if text.strip():
                            pages.append((idx, text.strip()))
                finally:
                    doc.close()
            except Exception as exc:
                raise ValidationError(f"Failed to extract text from PDF '{filename}': {exc}") from exc
            if not pages:
                raise ValidationError(
                    f"PDF '{filename}' contains no extractable text (OCR is not enabled in local edition)."
                )
            return pages

        if ext in {".txt", ".md", ".markdown"}:
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                text = content.decode("latin-1", errors="replace")
            if not text.strip():
                raise ValidationError(f"Document '{filename}' is empty.")
            return [(None, text.strip())]

        if ext == ".json":
            try:
                parsed = json.loads(content.decode("utf-8"))
            except Exception as exc:
                raise ValidationError(f"Invalid JSON document '{filename}': {exc}") from exc
            pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
            if not pretty.strip():
                raise ValidationError(f"JSON document '{filename}' is empty.")
            return [(None, pretty)]

        raise ValidationError(f"Unsupported document extension: {ext}")

    def ingest_bytes(
        self,
        principal: Principal,
        filename: str,
        content_type: str,
        content: bytes,
        title: Optional[str] = None,
        classification: str = ClassificationLevel.INTERNAL.value,
        revision: str = "1.0",
        allowed_roles: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        # Validate filename & extension
        clean_filename = os.path.basename(filename or "document.txt").replace("..", "_")
        ext = Path(clean_filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ValidationError(
                f"File extension '{ext}' is not supported. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
            )

        norm_mime = (content_type or "application/octet-stream").split(";")[0].strip().lower()
        allowed_mimes = ALLOWED_MIME_BY_EXT.get(ext, set())
        if norm_mime not in allowed_mimes and norm_mime not in settings.ALLOWED_UPLOAD_MIME_TYPES:
            raise ValidationError(
                f"MIME type '{norm_mime}' is not permitted for '{ext}' files."
            )

        max_bytes = settings.max_upload_bytes()
        if len(content) == 0:
            raise ValidationError("Uploaded file is empty.")
        if len(content) > max_bytes:
            raise ValidationError(
                f"File size {len(content)} bytes exceeds maximum {settings.MAX_UPLOAD_SIZE_MB} MB."
            )

        valid_classifications = {c.value for c in ClassificationLevel}
        if classification not in valid_classifications:
            raise ValidationError(f"Invalid classification '{classification}'.")

        if classification in ("CONFIDENTIAL", "RESTRICTED"):
            decision = self.policy.evaluate(principal, "source.write", "source:uploaded", "knowledge_ingestion")
            if "supervisor" not in principal.roles and "runtime_admin" not in principal.roles:
                raise PolicyDeniedError(
                    "Only supervisors or runtime administrators may ingest CONFIDENTIAL/RESTRICTED documents."
                )
            _ = decision

        # Extract text BEFORE persisting metadata so failed extraction never leaves partial state
        pages = self._extract_pages(content, ext, clean_filename)

        file_id = f"fil_{uuid.uuid4().hex[:12]}"
        source_id = f"source:upload-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc).isoformat()
        doc_title = (title or Path(clean_filename).stem).strip() or clean_filename
        roles_list = allowed_roles or (
            ["supervisor", "runtime_admin"]
            if classification in ("CONFIDENTIAL", "RESTRICTED")
            else ["operator", "supervisor", "runtime_admin"]
        )

        # Store original file
        storage_uri = self.storage.upload_file(file_id, content, norm_mime, clean_filename)
        file_meta = {
            "file_id": file_id,
            "filename": clean_filename,
            "content_type": norm_mime,
            "size_bytes": len(content),
            "storage_uri": storage_uri,
            "source_id": source_id,
            "uploaded_by": principal.principal_id,
            "tenant_id": principal.tenant_id,
            "created_at": now,
        }
        self.repo.set("files", file_id, file_meta)

        # Save extracted text snapshot
        extracted_dir = settings.resolved_data_dir() / "extracted"
        extracted_dir.mkdir(parents=True, exist_ok=True)
        full_text = "\n\n".join(
            f"[Page {p}]\n{txt}" if p is not None else txt for p, txt in pages
        )
        (extracted_dir / f"{file_id}.txt").write_text(full_text, encoding="utf-8")

        # Chunk & persist
        created_chunks: List[Dict[str, Any]] = []
        chunk_idx = 0
        for page_num, page_text in pages:
            for piece in chunk_text(page_text):
                chunk_idx += 1
                chunk_id = f"chk_{hashlib.sha1(f'{source_id}:{chunk_idx}:{piece[:40]}'.encode()).hexdigest()[:12]}"
                loc = f"Page {page_num} · Chunk {chunk_idx}" if page_num is not None else f"Chunk {chunk_idx}"
                chunk_doc = {
                    "chunk_id": chunk_id,
                    "source_id": source_id,
                    "source_title": doc_title,
                    "source_revision": revision,
                    "status": "ACTIVE",
                    "page": page_num,
                    "location": loc,
                    "content": piece,
                    "classification": classification,
                    "allowed_roles": roles_list,
                    "trust_score": 0.92,
                    "tenant_id": principal.tenant_id,
                    "created_at": now,
                    "file_id": file_id,
                    "filename": clean_filename,
                }
                self.repo.set("knowledge_chunks", chunk_id, chunk_doc)
                created_chunks.append(chunk_doc)

        source_doc = {
            "source_id": source_id,
            "title": doc_title,
            "filename": clean_filename,
            "file_id": file_id,
            "tenant_id": principal.tenant_id,
            "classification": classification,
            "status": "ACTIVE",
            "revision": revision,
            "trust_score": 0.92,
            "allowed_roles": roles_list,
            "source_type": "uploaded_document",
            "chunk_count": len(created_chunks),
            "uploaded_by": principal.principal_id,
            "created_at": now,
            "updated_at": now,
        }
        self.repo.set("knowledge_sources", source_id, source_doc)

        # Register in Information Highways graph
        self.repo.set(
            "graph_nodes",
            source_id,
            {
                "node_id": source_id,
                "label": doc_title,
                "type": "source",
                "tenant_id": principal.tenant_id,
                "classification": classification,
                "trust_score": 0.92,
                "status": "ACTIVE",
                "allowed_roles": roles_list,
            },
        )
        edge_id = f"edge_upload_{file_id}"
        self.repo.set(
            "graph_edges",
            edge_id,
            {
                "edge_id": edge_id,
                "tenant_id": principal.tenant_id,
                "source_node": source_id,
                "target_node": "agent:research",
                "relationship": "provides_context",
                "edge_type": "PROVIDES_CONTEXT",
                "status": "ACTIVE",
                "enabled": True,
                "allowed_roles": roles_list,
                "classification": classification,
                "weight": 0.92,
            },
        )
        meta = self.repo.get("graph_meta", "current") or {"version": 1, "tenant_id": principal.tenant_id}
        self.repo.set(
            "graph_meta",
            "current",
            {
                **meta,
                "version": int(meta.get("version", 1)) + 1,
                "updated_at": now,
            },
        )

        self.audit.record_event(
            event_type="DOCUMENT_INGESTED",
            principal_id=principal.principal_id,
            tenant_id=principal.tenant_id,
            action="knowledge.ingest",
            resource_id=source_id,
            policy_decision="ALLOW",
            reason_code="PERMITTED_LOCAL_INGESTION",
            details={
                "file_id": file_id,
                "filename": clean_filename,
                "classification": classification,
                "chunk_count": len(created_chunks),
            },
        )

        return {
            "source": source_doc,
            "file": file_meta,
            "chunk_count": len(created_chunks),
        }
