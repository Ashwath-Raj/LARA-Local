import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, File, Response, UploadFile, status

from backend.app.adapters.storage import get_storage_adapter
from backend.app.core.config import settings
from backend.app.core.dependencies import get_current_principal
from backend.app.core.errors import NotFoundError, ValidationError
from backend.app.domain.models import Principal
from backend.app.repositories.base import get_repository
from backend.app.services.audit import AuditService

router = APIRouter(prefix="/files", tags=["files"])
repo = get_repository()
storage = get_storage_adapter()
audit = AuditService(repo)


@router.get("")
def list_files(principal: Principal = Depends(get_current_principal)) -> List[Dict[str, Any]]:
    files = repo.list_by_tenant("files", principal.tenant_id)
    files.sort(key=lambda f: f.get("created_at", ""), reverse=True)
    return files


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    if content_type not in settings.ALLOWED_UPLOAD_MIME_TYPES:
        raise ValidationError(
            f"Content-type '{content_type}' is not permitted. Allowed: {settings.ALLOWED_UPLOAD_MIME_TYPES}"
        )

    clean_filename = os.path.basename(file.filename or "upload.bin").replace("..", "_")
    content = await file.read()
    max_bytes = min(settings.MAX_UPLOAD_SIZE_BYTES, settings.max_upload_bytes())
    if len(content) > max_bytes:
        raise ValidationError(
            f"File size {len(content)} bytes exceeds maximum allowed of {max_bytes} bytes"
        )

    file_id = f"fil_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    storage_uri = storage.upload_file(file_id, content, content_type, clean_filename)

    meta = {
        "file_id": file_id,
        "filename": clean_filename,
        "content_type": content_type,
        "size_bytes": len(content),
        "storage_uri": storage_uri,
        "uploaded_by": principal.principal_id,
        "tenant_id": principal.tenant_id,
        "created_at": now,
    }
    repo.set("files", file_id, meta)
    audit.record_event(
        event_type="FILE_UPLOADED",
        principal_id=principal.principal_id,
        tenant_id=principal.tenant_id,
        action="file.upload",
        resource_id=file_id,
        policy_decision="ALLOW",
        details={"filename": clean_filename, "size_bytes": len(content)},
    )
    return meta


@router.get("/{file_id}")
def get_file_metadata(
    file_id: str,
    principal: Principal = Depends(get_current_principal),
) -> Dict[str, Any]:
    meta = repo.get("files", file_id)
    if not meta or meta.get("tenant_id") != principal.tenant_id:
        raise NotFoundError(f"File '{file_id}' not found")
    return meta


@router.get("/{file_id}/download")
def download_file(
    file_id: str,
    principal: Principal = Depends(get_current_principal),
):
    meta = repo.get("files", file_id)
    if not meta or meta.get("tenant_id") != principal.tenant_id:
        raise NotFoundError(f"File '{file_id}' not found")

    content, content_type = storage.download_file(file_id)
    filename = meta.get("filename", f"{file_id}.bin")
    audit.record_event(
        event_type="FILE_DOWNLOADED",
        principal_id=principal.principal_id,
        tenant_id=principal.tenant_id,
        action="file.download",
        resource_id=file_id,
        policy_decision="ALLOW",
        details={"filename": filename},
    )

    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
