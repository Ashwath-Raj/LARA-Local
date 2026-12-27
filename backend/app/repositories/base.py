import copy
import json
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[3]


class BaseRepository(ABC):
    @abstractmethod
    def get(self, collection: str, doc_id: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def set(self, collection: str, doc_id: str, data: Dict[str, Any]) -> None:
        pass

    @abstractmethod
    def list(self, collection: str, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def update(self, collection: str, doc_id: str, updates: Dict[str, Any]) -> None:
        pass

    @abstractmethod
    def delete(self, collection: str, doc_id: str) -> bool:
        pass

    @abstractmethod
    def list_by_tenant(self, collection: str, tenant_id: str) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def count(self, collection: str, filters: Optional[Dict[str, Any]] = None) -> int:
        pass


class InMemoryRepository(BaseRepository):
    """In-memory repository for isolated unit tests."""

    def __init__(self, load_fixtures: bool = True):
        self._storage: Dict[str, Dict[str, Dict[str, Any]]] = {}
        if load_fixtures:
            self.load_synthetic_fixtures()

    def load_synthetic_fixtures(self):
        from backend.app.core.config import settings
        from backend.app.core.security import hash_password

        users_file = ROOT / "data" / "synthetic" / "users.json"
        if users_file.exists():
            data = json.loads(users_file.read_text(encoding="utf-8"))
            default_tenant = data.get("tenant_id", "demo-enterprise")
            for p in data.get("principals", []):
                p_copy = dict(p)
                p_copy.setdefault("tenant_id", default_tenant)
                if "password_hash" not in p_copy:
                    p_copy["password_hash"] = hash_password(settings.DEMO_PASSWORD)
                self.set("principals", p_copy["principal_id"], p_copy)

        nodes_file = ROOT / "data" / "synthetic" / "graph_nodes.json"
        if nodes_file.exists():
            for node in json.loads(nodes_file.read_text(encoding="utf-8")):
                self.set("graph_nodes", node["node_id"], node)

        edges_file = ROOT / "data" / "synthetic" / "graph_edges.json"
        if edges_file.exists():
            for edge in json.loads(edges_file.read_text(encoding="utf-8")):
                self.set("graph_edges", edge["edge_id"], edge)

        self.set("graph_meta", "current", {"version": 1, "tenant_id": "demo-enterprise", "seed_version": "1.0.0"})

        for name in ["incidents", "assets", "maintenance_history", "vendor_contracts"]:
            f = ROOT / "data" / "synthetic" / f"{name}.json"
            if f.exists():
                self.set("sources", name, json.loads(f.read_text(encoding="utf-8")))

    def get(self, collection: str, doc_id: str) -> Optional[Dict[str, Any]]:
        doc = self._storage.get(collection, {}).get(doc_id)
        return copy.deepcopy(doc) if doc else None

    def set(self, collection: str, doc_id: str, data: Dict[str, Any]) -> None:
        self._storage.setdefault(collection, {})[doc_id] = copy.deepcopy(data)

    def list(self, collection: str, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        coll = self._storage.get(collection, {})
        results = [copy.deepcopy(v) for v in coll.values()]
        if filters:
            for k, val in filters.items():
                results = [r for r in results if r.get(k) == val]
        return results

    def list_by_tenant(self, collection: str, tenant_id: str) -> List[Dict[str, Any]]:
        return self.list(collection, filters={"tenant_id": tenant_id})

    def count(self, collection: str, filters: Optional[Dict[str, Any]] = None) -> int:
        return len(self.list(collection, filters=filters))

    def update(self, collection: str, doc_id: str, updates: Dict[str, Any]) -> None:
        if collection in self._storage and doc_id in self._storage[collection]:
            self._storage[collection][doc_id].update(copy.deepcopy(updates))
        else:
            self.set(collection, doc_id, updates)

    def delete(self, collection: str, doc_id: str) -> bool:
        coll = self._storage.get(collection, {})
        if doc_id not in coll:
            return False
        del coll[doc_id]
        return True


# Global repository instance
_repo_instance: Optional[BaseRepository] = None


def get_repository() -> BaseRepository:
    global _repo_instance
    if _repo_instance is None:
        if os.environ.get("LARA_REPO_MODE") == "memory":
            _repo_instance = InMemoryRepository()
        else:
            from backend.app.repositories.json_repository import JsonRepository
            _repo_instance = JsonRepository()
    return _repo_instance


def reset_repository_cache() -> None:
    global _repo_instance
    _repo_instance = None
