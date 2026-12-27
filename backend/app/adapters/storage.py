import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, Tuple

from backend.app.core.config import settings
from backend.app.core.errors import NotFoundError, StorageError

_SAFE_FILE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


class BaseStorageAdapter(ABC):
    @abstractmethod
    def upload_file(self, file_id: str, content: bytes, content_type: str, filename: str) -> str:
        """Uploads file content and returns its canonical storage URI."""
        pass

    @abstractmethod
    def download_file(self, file_id: str) -> Tuple[bytes, str]:
        """Downloads file content and returns (bytes, content_type)."""
        pass

    @abstractmethod
    def delete_file(self, file_id: str) -> bool:
        """Deletes file content from storage."""
        pass


class LocalStorageAdapter(BaseStorageAdapter):
    """Local disk storage adapter for uploaded documents and artifacts."""

    def __init__(self, upload_dir: Optional[Path] = None):
        self.upload_dir = Path(upload_dir) if upload_dir else settings.resolved_upload_dir()
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, file_id: str) -> Path:
        if not _SAFE_FILE_ID_RE.match(file_id):
            raise StorageError(f"Invalid file identifier: '{file_id}'")
        resolved_base = self.upload_dir.resolve()
        candidate = (resolved_base / file_id).resolve()
        if candidate.parent != resolved_base:
            raise StorageError("Path traversal detected in file identifier")
        return candidate

    def upload_file(self, file_id: str, content: bytes, content_type: str, filename: str) -> str:
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        safe_path = self._safe_path(file_id)
        try:
            safe_path.write_bytes(content)
            meta_path = safe_path.with_suffix(".mime")
            meta_path.write_text(content_type or "application/octet-stream", encoding="utf-8")
        except Exception as exc:
            raise StorageError(f"Local storage write failed: {exc}") from exc
        return f"local://{file_id}"

    def download_file(self, file_id: str) -> Tuple[bytes, str]:
        safe_path = self._safe_path(file_id)
        if not safe_path.exists():
            raise NotFoundError(f"File '{file_id}' not found in storage")
        meta_path = safe_path.with_suffix(".mime")
        content_type = (
            meta_path.read_text(encoding="utf-8").strip()
            if meta_path.exists()
            else "application/octet-stream"
        )
        return safe_path.read_bytes(), content_type

    def delete_file(self, file_id: str) -> bool:
        safe_path = self._safe_path(file_id)
        deleted = False
        if safe_path.exists():
            safe_path.unlink()
            deleted = True
        meta_path = safe_path.with_suffix(".mime")
        if meta_path.exists():
            meta_path.unlink()
        return deleted


_storage_instance: Optional[BaseStorageAdapter] = None


def get_storage_adapter() -> BaseStorageAdapter:
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = LocalStorageAdapter()
    return _storage_instance
