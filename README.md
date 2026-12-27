# LARA — Lattice Agentic Runtime Accelerator (Local-First Edition)

LARA runs a simulated maintenance investigation on one computer. An operator can retrieve documents, inspect supporting evidence and request an action. A supervisor reviews the request in a separate account. Ollama provides local inference. Selecting Gemini sends requests to an external service.

## Architecture

- **Frontend**: React 19 + TypeScript + Vite (`127.0.0.1:5173`), Bright Lattice UI, including **LARA Assistant** and **Knowledge Base**.
- **Backend**: FastAPI + Uvicorn (`127.0.0.1:8000`, single-worker for safe local JSON persistence).
- **Persistence**: Atomic, thread-safe local JSON collections under `data/local/collections/` (`JsonRepository`).
- **Local AI**: Local **Ollama** (`http://127.0.0.1:11434`, default model `gemma4:e2b-it-q4_K_M`) with optional **Gemini Developer API** (`google-genai` SDK) when `GEMINI_API_KEY` is configured in `.env`.
- **Retrieval & Graph**: Local PDF/TXT/MD/JSON document ingestion (`PyMuPDF`), permission-aware BM25 lexical retrieval, and NetworkX Information Highways.

## Prerequisites

- Python 3.12+
- Node.js 20+ & npm
- Ollama (`ollama serve`) with `gemma4:e2b-it-q4_K_M` pulled

## Setup

```bash
./scripts/setup_local.sh
```

Save the initial generated credentials printed once by `bootstrap_local.py` for:
- `usr_operator_01` (Local Operator)
- `usr_supervisor_01` (Local Supervisor)
- `usr_admin_01` (Local Administrator)

## Start & Stop

```bash
./scripts/dev.sh
```

- Frontend URL: `http://127.0.0.1:5173`
- Backend URL: `http://127.0.0.1:8000`
- Stop cleanly with `Ctrl+C` or `./scripts/stop.sh`.

## Model Provider Configuration

- Default: `LLM_PROVIDER=ollama` (`OLLAMA_MODEL=gemma4:e2b-it-q4_K_M`).
- Optional Gemini Developer API: set `GEMINI_API_KEY` in `.env` (never committed to Git). Select Gemini explicitly in **LARA Assistant**.

## Uploading Local Documents & Using LARA Assistant

1. Open **Knowledge Base** in the sidebar to upload `.pdf`, `.txt`, `.md`, or `.json` files and test BM25 search.
2. Open **LARA Assistant** to chat with Ollama or Gemini, toggle local RAG grounding, and inspect cited sources.

## Running Investigations

1. Click **Start Investigation** on Overview or Investigations.
2. LARA executes Planning -> Information Highways Routing -> BM25 Retrieval -> Research Agent -> Analysis Agent -> Verification Agent -> Action Gateway in the background.
3. Simulated maintenance actions require a second authorized user (`usr_supervisor_01`) to approve under Separation of Duties.

## Running Tests

```bash
# Backend
.venv/bin/python -m pytest -q

# Frontend
cd frontend
npx oxlint src
npm test
npm run build
```

## Static Single-Origin Serving

`cd frontend && npm run build` compiles the SPA into `backend/app/static/`, allowing FastAPI on `http://127.0.0.1:8000` to serve both API and UI directly.

## Troubleshooting

- **Ollama disconnected**: Run `ollama serve` and verify `ollama list` shows `gemma4:e2b-it-q4_K_M`.
- **Reset local data**: Run `.venv/bin/python scripts/seed_local.py --reset` (creates a timestamped backup in `data/local/backups/` first).
- **Single-process constraint**: Always run Uvicorn with `--workers 1` for local JSON file consistency.

[Project state and verification results](PROJECT_STATE.md)
