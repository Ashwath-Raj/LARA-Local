#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

APP_HOST="${APP_HOST:-127.0.0.1}"
APP_PORT="${APP_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

mkdir -p logs data/local/collections data/local/uploads data/local/extracted data/local/indexes data/local/backups

check_port() {
  local port="$1"
  if ss -ltn 2>/dev/null | grep -q ":${port} "; then
    return 0
  fi
  return 1
}

if check_port "$APP_PORT"; then
  echo "ERROR: Backend port ${APP_PORT} is already in use. Run ./scripts/stop.sh or free port ${APP_PORT}." >&2
  exit 1
fi
if check_port "$FRONTEND_PORT"; then
  echo "ERROR: Frontend port ${FRONTEND_PORT} is already in use. Run ./scripts/stop.sh or free port ${FRONTEND_PORT}." >&2
  exit 1
fi

echo "==> Ensuring local seed and principals exist..."
.venv/bin/python scripts/seed_local.py
.venv/bin/python scripts/bootstrap_local.py

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  echo ""
  echo "==> Shutting down LARA Local Edition..."
  if [ -n "$FRONTEND_PID" ] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill "$FRONTEND_PID" 2>/dev/null || true
    wait "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
  rm -f logs/backend.pid logs/frontend.pid
  echo "==> Shutdown complete."
}
trap cleanup INT TERM EXIT

echo "==> Starting FastAPI backend (single-worker for local JSON safety)..."
.venv/bin/uvicorn backend.app.main:app --host "$APP_HOST" --port "$APP_PORT" --workers 1 > logs/backend.log 2>&1 &
BACKEND_PID=$!
echo "$BACKEND_PID" > logs/backend.pid

echo "==> Starting Vite frontend..."
(cd frontend && npm run dev -- --host "$APP_HOST" --port "$FRONTEND_PORT") > logs/frontend.log 2>&1 &
FRONTEND_PID=$!
echo "$FRONTEND_PID" > logs/frontend.pid

sleep 2
echo ""
echo "========================================================="
echo "  LARA Local Edition is running!"
echo "  Frontend URL : http://${APP_HOST}:${FRONTEND_PORT}"
echo "  Backend URL  : http://${APP_HOST}:${APP_PORT}"
echo "  API Docs     : http://${APP_HOST}:${APP_PORT}/docs"
echo "  Backend log  : logs/backend.log"
echo "  Frontend log : logs/frontend.log"
echo "  Press Ctrl+C to stop both services."
echo "========================================================="
echo ""

wait "$BACKEND_PID" "$FRONTEND_PID"
