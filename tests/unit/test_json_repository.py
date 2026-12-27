import json
import threading
from pathlib import Path

import pytest

from backend.app.repositories.json_repository import CorruptCollectionError, JsonRepository


def test_json_repository_crud_and_persistence(tmp_path: Path):
    repo = JsonRepository(data_dir=tmp_path)
    assert repo.list("missing_coll") == []
    assert repo.get("missing_coll", "id1") is None

    repo.set("tasks", "tsk_1", {"task_id": "tsk_1", "tenant_id": "demo-enterprise", "status": "QUEUED"})
    repo.set("tasks", "tsk_2", {"task_id": "tsk_2", "tenant_id": "other-tenant", "status": "COMPLETED"})

    # Re-instantiate from same directory to verify disk persistence
    repo2 = JsonRepository(data_dir=tmp_path)
    assert repo2.get("tasks", "tsk_1")["status"] == "QUEUED"
    assert repo2.count("tasks") == 2
    assert len(repo2.list_by_tenant("tasks", "demo-enterprise")) == 1

    repo2.update("tasks", "tsk_1", {"status": "COMPLETED"})
    assert repo2.get("tasks", "tsk_1")["status"] == "COMPLETED"

    assert repo2.delete("tasks", "tsk_2") is True
    assert repo2.delete("tasks", "tsk_2") is False
    assert repo2.count("tasks") == 1


def test_json_repository_corrupt_json_error(tmp_path: Path):
    repo = JsonRepository(data_dir=tmp_path)
    bad_file = tmp_path / "collections" / "tasks.json"
    bad_file.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(CorruptCollectionError, match="Corrupt JSON in collection 'tasks'"):
        repo.get("tasks", "tsk_1")


def test_json_repository_backup_and_reset(tmp_path: Path):
    repo = JsonRepository(data_dir=tmp_path)
    repo.set("tasks", "tsk_1", {"task_id": "tsk_1", "status": "COMPLETED"})

    repo.reset_collection("tasks", backup_first=True)
    assert repo.count("tasks") == 0
    backups = list((tmp_path / "backups").glob("backup_*_pre_reset_tasks"))
    assert len(backups) == 1
    backed_up = json.loads((backups[0] / "tasks.json").read_text(encoding="utf-8"))
    assert "tsk_1" in backed_up


def test_json_repository_concurrent_writes(tmp_path: Path):
    repo = JsonRepository(data_dir=tmp_path)
    errors = []

    def worker(idx: int):
        try:
            for j in range(10):
                repo.set("concurrent", f"item_{idx}_{j}", {"idx": idx, "j": j})
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert repo.count("concurrent") == 40
