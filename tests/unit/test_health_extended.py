import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.repositories.base import InMemoryRepository


@pytest.fixture
def client():
    return TestClient(app)


def test_readiness_healthy_in_memory(client):
    """Verify /health/ready returns 200 with all local component details."""
    res = client.get("/api/v1/health/ready")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ready"
    components = data["components"]
    assert components["json_repository"]["status"] == "ok"
    assert components["upload_storage"]["status"] == "ok"
    assert components["principals"]["status"] == "ok"
    assert components["principals"]["count"] > 0
    assert "ollama" in components
    assert "gemini" in components
    assert "knowledge_index" in components
    assert components["background_worker"]["status"] == "ok"


def test_readiness_fails_when_principals_uninitialized(client, monkeypatch):
    """Verify /health/ready returns 503 if repository is reachable but zero principals are bootstrapped."""
    from backend.app.repositories import base

    empty_repo = InMemoryRepository()
    empty_repo._storage["principals"] = {}
    monkeypatch.setattr(base, "get_repository", lambda: empty_repo)

    res = client.get("/api/v1/health/ready")
    assert res.status_code == 503
    data = res.json()
    assert data["status"] == "not_ready"
    assert data["components"]["principals"]["status"] == "uninitialized"


def test_readiness_fails_when_database_down(client, monkeypatch):
    """Verify /health/ready returns 503 if repository check throws an exception."""
    from backend.app.repositories import base

    class FailingRepo:
        def get(self, *args, **kwargs):
            raise ConnectionError("Local JSON read failure")

        def list(self, *args, **kwargs):
            raise ConnectionError("Local JSON read failure")

    monkeypatch.setattr(base, "get_repository", lambda: FailingRepo())

    res = client.get("/api/v1/health/ready")
    assert res.status_code == 503
    data = res.json()
    assert data["status"] == "not_ready"
    assert data["components"]["json_repository"]["status"] == "down"
