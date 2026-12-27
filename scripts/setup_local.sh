#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> Detecting Python..."
if command -v python3.12 >/dev/null 2>&1; then
  PYTHON_BIN="python3.12"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
else
  echo "ERROR: Python 3 is required." >&2
  exit 1
fi
echo "Using $PYTHON_BIN ($($PYTHON_BIN --version))"

echo "==> Creating .venv if missing..."
if [ ! -d ".venv" ]; then
  "$PYTHON_BIN" -m venv .venv
fi

echo "==> Installing backend dependencies..."
.venv/bin/pip install --upgrade pip >/dev/null
.venv/bin/pip install -r requirements.txt

echo "==> Installing frontend dependencies..."
(cd frontend && npm ci)

echo "==> Creating local data directories..."
mkdir -p data/local/collections data/local/uploads data/local/extracted data/local/indexes data/local/backups logs

if [ ! -f ".env" ]; then
  echo "==> Creating .env from .env.example..."
  cp .env.example .env
else
  echo "==> Retaining existing .env"
fi

echo "==> Seeding local JSON collections..."
.venv/bin/python scripts/seed_local.py

echo "==> Bootstrapping local demo credentials..."
.venv/bin/python scripts/bootstrap_local.py

echo "==> Checking Ollama availability..."
.venv/bin/python scripts/check_local.py || true

echo "==> Setup complete. Run ./scripts/dev.sh to start LARA Local Edition."
