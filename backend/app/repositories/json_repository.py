import copy
import json
import os
import re
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.core.config import settings
from backend.app.repositories.base import BaseRepository

_SAFE_COLLECTION_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


class CorruptCollectionError(RuntimeError):
    """Raised when a local JSON collection file cannot be parsed or has an invalid schema."""


class JsonRepository(BaseRepository):
    """
    Thread-safe, atomic-write local JSON persistence repository.

    Designed for single-process local development (uvicorn with 1 worker).
    Stores each collection as a JSON object keyed by document ID under:
        <data_dir>/collections/<collection>.json
    """

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = Path(data_dir) if data_dir else settings.resolved_data_dir()
        self.collections_dir = self.data_dir / "collections"
        self.uploads_dir = self.data_dir / "uploads"
        self.extracted_dir = self.data_dir / "extracted"
        self.indexes_dir = self.data_dir / "indexes"
        self.backups_dir = self.data_dir / "backups"
        self._lock = threading.RLock()
        self._ensure_directories()

    def _ensure_directories(self) -> None:
        for d in (
            self.data_dir,
            self.collections_dir,
            self.uploads_dir,
            self.extracted_dir,
            self.indexes_dir,
            self.backups_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def _collection_path(self, collection: str) -> Path:
        if not _SAFE_COLLECTION_RE.match(collection):
            raise ValueError(f"Invalid collection name: '{collection}'")
        return self.collections_dir / f"{collection}.json"

    def _read_collection(self, collection: str) -> Dict[str, Dict[str, Any]]:
        path = self._collection_path(collection)
        if not path.exists():
            return {}
        try:
            raw = path.read_text(encoding="utf-8")
            if not raw.strip():
                return {}
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CorruptCollectionError(
                f"Corrupt JSON in collection '{collection}' at {path}: {exc}"
            ) from exc
        if not isinstance(data, dict):
            raise CorruptCollectionError(
                f"Invalid schema in collection '{collection}' at {path}: expected JSON object, got {type(data).__name__}"
            )
        return data

    def _write_collection(self, collection: str, data: Dict[str, Dict[str, Any]]) -> None:
        path = self._collection_path(collection)
        self.collections_dir.mkdir(parents=True, exist_ok=True)
        # Validate JSON serialization before touching disk
        serialized = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
        fd, tmp_path = tempfile.mkstemp(
            prefix=f".{collection}.",
            suffix=".tmp",
            dir=str(self.collections_dir),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(serialized)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def get(self, collection: str, doc_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_collection(collection)
            doc = data.get(doc_id)
            return copy.deepcopy(doc) if doc is not None else None

    def set(self, collection: str, doc_id: str, data: Dict[str, Any]) -> None:
        with self._lock:
            coll = self._read_collection(collection)
            coll[doc_id] = copy.deepcopy(data)
            self._write_collection(collection, coll)

    def update(self, collection: str, doc_id: str, updates: Dict[str, Any]) -> None:
        with self._lock:
            coll = self._read_collection(collection)
            if doc_id in coll and isinstance(coll[doc_id], dict):
                coll[doc_id].update(copy.deepcopy(updates))
            else:
                coll[doc_id] = copy.deepcopy(updates)
            self._write_collection(collection, coll)

    def delete(self, collection: str, doc_id: str) -> bool:
        with self._lock:
            coll = self._read_collection(collection)
            if doc_id not in coll:
                return False
            del coll[doc_id]
            self._write_collection(collection, coll)
            return True

    def list(self, collection: str, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        with self._lock:
            coll = self._read_collection(collection)
            results = [copy.deepcopy(v) for v in coll.values()]
            if filters:
                for k, val in filters.items():
                    results = [r for r in results if r.get(k) == val]
            return results

    def list_by_tenant(self, collection: str, tenant_id: str) -> List[Dict[str, Any]]:
        return self.list(collection, filters={"tenant_id": tenant_id})

    def count(self, collection: str, filters: Optional[Dict[str, Any]] = None) -> int:
        return len(self.list(collection, filters=filters))

    def backup(self, label: Optional[str] = None) -> Path:
        """Create a timestamped backup of all collections."""
        with self._lock:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            suffix = f"_{label}" if label else ""
            target = self.backups_dir / f"backup_{stamp}{suffix}"
            target.mkdir(parents=True, exist_ok=True)
            for file in self.collections_dir.glob("*.json"):
                shutil.copy2(file, target / file.name)
            return target

    def reset_collection(self, collection: str, backup_first: bool = True) -> None:
        with self._lock:
            path = self._collection_path(collection)
            if backup_first and path.exists():
                self.backup(label=f"pre_reset_{collection}")
            self._write_collection(collection, {})

    def health_check(self) -> Dict[str, Any]:
        with self._lock:
            try:
                self._ensure_directories()
                collections = [p.stem for p in self.collections_dir.glob("*.json")]
                return {
                    "status": "ok",
                    "backend": "local_json",
                    "data_dir": str(self.data_dir),
                    "collections_count": len(collections),
                }
            except Exception as exc:
                return {
                    "status": "error",
                    "backend": "local_json",
                    "error": str(exc),
                }
