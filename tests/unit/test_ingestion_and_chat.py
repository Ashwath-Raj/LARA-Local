from pathlib import Path

import pytest

from backend.app.adapters.model_base import BaseModelAdapter, ModelResponse, ModelUnavailableError
from backend.app.adapters.storage import LocalStorageAdapter
from backend.app.core.errors import PolicyDeniedError, ValidationError
from backend.app.domain.models import Principal, TaskStatusEnum
from backend.app.repositories.base import InMemoryRepository
from backend.app.services.chat import ChatService
from backend.app.services.ingestion import DocumentIngestionService
from backend.app.services.orchestrator import OrchestratorService
from backend.app.services.retrieval import DeterministicKnowledgeRetrievalEngine


class _FakeModelAdapter(BaseModelAdapter):
    provider_name = "ollama"
    model = "gemma4:e2b-it-q4_K_M"
    is_local = True

    async def generate_text(self, messages, system_prompt=None, **kwargs):
        return ModelResponse(
            provider="ollama",
            model="gemma4:e2b-it-q4_K_M",
            content="Based on SOP-MNT-014, vibration above 7.0 mm/s requires seal inspection.",
            is_local=True,
        )

    async def generate_structured(self, messages, schema, system_prompt=None, **kwargs):
        raise ModelUnavailableError("Simulated model outage", provider="ollama")

    async def health_check(self):
        return {"status": "ready"}

    async def list_models(self):
        return ["gemma4:e2b-it-q4_K_M"]


def test_document_ingestion_and_bm25_retrieval(tmp_path: Path):
    repo = InMemoryRepository()
    storage = LocalStorageAdapter(upload_dir=tmp_path / "uploads")
    ingestion = DocumentIngestionService(repo=repo, storage=storage)
    retrieval = DeterministicKnowledgeRetrievalEngine(repo=repo)

    op = Principal(
        principal_id="usr_operator_01",
        display_name="Local Operator",
        roles=["operator"],
        attributes={"clearance": "internal"},
        tenant_id="demo-enterprise",
    )
    sup = Principal(
        principal_id="usr_supervisor_01",
        display_name="Local Supervisor",
        roles=["supervisor"],
        attributes={"clearance": "confidential"},
        tenant_id="demo-enterprise",
    )

    # Ingest an internal markdown SOP
    res = ingestion.ingest_bytes(
        principal=op,
        filename="../../evil/pump_seal_notes.md",
        content_type="text/markdown",
        content=b"# Pump Seal Flush Procedure\nAlways verify bearing temperature <= 80 degC and flush seal line.",
        title="Pump Seal Flush Notes",
        classification="INTERNAL",
        revision="1.1",
    )
    assert res["source"]["source_id"].startswith("source:upload-")
    assert res["chunk_count"] == 1

    # Search retrieves the newly ingested document
    search_res = retrieval.retrieve("flush seal line bearing temperature", principal=op)
    assert any(ev.source_title == "Pump Seal Flush Notes" for ev in search_res.evidence)

    # Operator cannot ingest CONFIDENTIAL documents
    with pytest.raises(PolicyDeniedError):
        ingestion.ingest_bytes(
            principal=op,
            filename="secret.txt",
            content_type="text/plain",
            content=b"confidential content",
            classification="CONFIDENTIAL",
        )

    # Supervisor can ingest CONFIDENTIAL, and Operator cannot retrieve it
    conf_res = ingestion.ingest_bytes(
        principal=sup,
        filename="warranty_addendum.txt",
        content_type="text/plain",
        content=b"Asterion secret warranty addendum for turbine Z-999.",
        title="Turbine Z-999 Confidential Addendum",
        classification="CONFIDENTIAL",
    )
    op_search = retrieval.retrieve("turbine Z-999 addendum", principal=op)
    assert all(ev.source_id != conf_res["source"]["source_id"] for ev in op_search.evidence)

    # Unsupported extension rejected
    with pytest.raises(ValidationError):
        ingestion.ingest_bytes(
            principal=op,
            filename="malware.exe",
            content_type="application/octet-stream",
            content=b"MZ",
        )


@pytest.mark.asyncio
async def test_chat_service_rag_and_persistence(monkeypatch):
    repo = InMemoryRepository()
    retrieval = DeterministicKnowledgeRetrievalEngine(repo=repo)
    chat = ChatService(repo=repo, retrieval=retrieval)
    monkeypatch.setattr(chat.model_manager, "get_adapter", lambda provider=None: _FakeModelAdapter())

    op = Principal(
        principal_id="usr_operator_01",
        display_name="Local Operator",
        roles=["operator"],
        attributes={"clearance": "internal"},
        tenant_id="demo-enterprise",
    )

    sess = chat.create_session(op, title="Pump Check")
    reply = await chat.send_message(sess["session_id"], op, "What is the SOP-MNT-014 vibration threshold?")
    assert reply["assistant_message"]["grounding_label"] == "Grounded in local sources"
    assert len(reply["assistant_message"]["sources"]) > 0
    assert len(chat.list_messages(sess["session_id"], op)) == 2

    # Rename & delete
    renamed = chat.update_session(sess["session_id"], op, title="Pump P-204 Thread")
    assert renamed["title"] == "Pump P-204 Thread"
    chat.delete_session(sess["session_id"], op)
    assert chat.list_sessions(op) == []


def test_orchestrator_failure_and_interrupted_handling():
    repo = InMemoryRepository()
    orch = OrchestratorService(repo=repo, model_adapter=_FakeModelAdapter())
    op = Principal(
        principal_id="usr_operator_01",
        display_name="Local Operator",
        roles=["operator"],
        attributes={"clearance": "internal"},
        tenant_id="demo-enterprise",
    )

    # Model failure persists FAILED task with error (never fabricates output)
    task = orch.create_task(op, "Investigate pump P-204 vibration", background=False)
    assert task["status"] == TaskStatusEnum.FAILED.value
    assert "Simulated model outage" in task["result"]["error"]

    # Interrupted task recovery on startup
    repo.set("tasks", "tsk_inflight", {"task_id": "tsk_inflight", "status": TaskStatusEnum.RESEARCH.value})
    marked = orch.mark_interrupted_tasks()
    assert marked == 1
    assert repo.get("tasks", "tsk_inflight")["status"] == TaskStatusEnum.INTERRUPTED.value
