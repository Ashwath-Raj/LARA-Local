from fastapi import APIRouter, Response, status

from backend.app.adapters.gemini import GeminiDeveloperAdapter
from backend.app.adapters.ollama import OllamaAdapter
from backend.app.core.config import settings
import backend.app.repositories.base as repo_base

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", status_code=status.HTTP_200_OK)
def liveness():
    return {"status": "alive"}


@router.get("/ready", status_code=status.HTTP_200_OK)
async def readiness(response: Response):
    components: dict = {}
    is_ready = True
    errors = []

    # 1. Local JSON Repository
    repo = None
    try:
        repo = repo_base.get_repository()
        meta = repo.get("graph_meta", "current")
        if not meta:
            components["json_repository"] = {"status": "degraded", "detail": "graph_meta/current missing"}
            components["database"] = components["json_repository"]
        else:
            components["json_repository"] = {
                "status": "ok",
                "backend": "local_json",
                "version": meta.get("version", 1),
            }
            components["database"] = components["json_repository"]
    except Exception as e:
        is_ready = False
        components["json_repository"] = {"status": "down", "error": str(e)}
        components["database"] = components["json_repository"]
        errors.append(f"Database check failed: {str(e)}")

    # 2. Local Upload Storage
    try:
        upload_dir = settings.resolved_upload_dir()
        upload_dir.mkdir(parents=True, exist_ok=True)
        components["upload_storage"] = {
            "status": "ok",
            "writable": upload_dir.is_dir(),
        }
    except Exception as e:
        is_ready = False
        components["upload_storage"] = {"status": "error", "error": str(e)}
        errors.append(f"Upload storage check failed: {str(e)}")

    # 3. Principals Bootstrap State
    try:
        if repo:
            principals = repo.list("principals")
            if not principals:
                is_ready = False
                components["principals"] = {
                    "status": "uninitialized",
                    "detail": "Run scripts/bootstrap_local.py before serving",
                }
                errors.append("Zero principals provisioned")
            else:
                components["principals"] = {"status": "ok", "count": len(principals)}
    except Exception as e:
        is_ready = False
        components["principals"] = {"status": "error", "error": str(e)}
        errors.append(f"Principals check failed: {str(e)}")

    # 4. Knowledge Index
    try:
        if repo:
            sources_count = repo.count("knowledge_sources")
            chunks_count = repo.count("knowledge_chunks")
            components["knowledge_index"] = {
                "status": "ok" if chunks_count > 0 else "empty",
                "sources": sources_count,
                "chunks": chunks_count,
            }
    except Exception as e:
        components["knowledge_index"] = {"status": "error", "error": str(e)}

    # 5. Ollama Local Server & Configured Model (non-blocking tag check)
    ollama_health = await OllamaAdapter().health_check()
    components["ollama"] = ollama_health

    # 6. Gemini Developer API Configuration (does NOT invoke external inference)
    gemini_health = await GeminiDeveloperAdapter().health_check(live_test=False)
    components["gemini"] = gemini_health

    # 7. Background Task Worker & Sandbox
    components["background_worker"] = {"status": "ok", "mode": "in_process_fastapi_background_tasks"}
    components["sandbox"] = {
        "status": "disabled_in_local_edition",
        "kill_switch": True,
    }

    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "not_ready",
            "errors": errors,
            "components": components,
        }

    return {
        "status": "ready",
        "components": components,
    }
