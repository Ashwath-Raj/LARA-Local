import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.routes import (
    agents,
    approvals,
    audit,
    auth,
    chat,
    evolution,
    files,
    governance,
    graph,
    health,
    knowledge,
    models,
    policies,
    tasks,
    tools,
)
from backend.app.core.config import settings
from backend.app.core.errors import LARAError
from backend.app.core.logging import setup_logging
from backend.app.services.orchestrator import OrchestratorService

setup_logging()
logger = logging.getLogger("lara.runtime")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Mark any active tasks left behind by a prior server crash/restart as INTERRUPTED
    interrupted = OrchestratorService().mark_interrupted_tasks()
    if interrupted:
        logger.warning("Marked %d in-flight task(s) as INTERRUPTED after restart.", interrupted)

    logger.info(
        "LARA Local Runtime started: env=%s host=%s port=%s llm_provider=%s ollama_model=%s gemini_key_configured=%s",
        settings.ENVIRONMENT,
        settings.APP_HOST,
        settings.APP_PORT,
        settings.LLM_PROVIDER,
        settings.OLLAMA_MODEL,
        settings.is_gemini_configured(),
    )
    yield
    logger.info("LARA Local Runtime shutting down.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# CORS middleware with explicit allowed origins (never wildcard * with credentials)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


# Correlation and Trace ID Middleware
@app.middleware("http")
async def add_correlation_headers(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
    trace_id = request.headers.get("X-Trace-ID") or f"trc_{uuid.uuid4().hex[:16]}"
    request.state.request_id = request_id
    request.state.trace_id = trace_id
    start_time = time.time()

    response = await call_next(request)

    duration = time.time() - start_time
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Trace-ID"] = trace_id
    response.headers["X-Response-Time"] = f"{duration:.3f}s"
    return response


# Structured Error Handling
@app.exception_handler(LARAError)
async def lara_exception_handler(request: Request, exc: LARAError):
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:12]}")
    trace_id = getattr(request.state, "trace_id", None)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "request_id": request_id,
                "trace_id": trace_id,
            }
        },
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:12]}")
    trace_id = getattr(request.state, "trace_id", None)
    logger.error("Unhandled exception [req=%s]: %s", request_id, type(exc).__name__, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An internal server error occurred. Inspect server diagnostic logs with request_id.",
                "request_id": request_id,
                "trace_id": trace_id,
            }
        },
    )


# Include API Routers under /api/v1
API_PREFIX = "/api/v1"
app.include_router(health.router, prefix=API_PREFIX)
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(tasks.router, prefix=API_PREFIX)
app.include_router(graph.router, prefix=API_PREFIX)
app.include_router(policies.router, prefix=API_PREFIX)
app.include_router(governance.router, prefix=API_PREFIX)
app.include_router(approvals.router, prefix=API_PREFIX)
app.include_router(evolution.router, prefix=API_PREFIX)
app.include_router(audit.router, prefix=API_PREFIX)
app.include_router(agents.router, prefix=API_PREFIX)
app.include_router(files.router, prefix=API_PREFIX)
app.include_router(tools.router, prefix=API_PREFIX)
app.include_router(knowledge.router, prefix=API_PREFIX)
app.include_router(chat.router, prefix=API_PREFIX)
app.include_router(models.router, prefix=API_PREFIX)

# Also expose health checks at root
app.include_router(health.router)

static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(static_dir) and os.path.exists(os.path.join(static_dir, "index.html")):
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
else:

    @app.get("/")
    def root():
        return {
            "service": "LARA Runtime Backend (Local Edition)",
            "version": settings.VERSION,
            "docs": "/docs",
            "api_v1": "/api/v1",
        }
