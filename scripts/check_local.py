#!/usr/bin/env python3
"""Check local LARA environment, JSON repository, Ollama connectivity, and Gemini config."""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.adapters.gemini import GeminiDeveloperAdapter
from backend.app.adapters.ollama import OllamaAdapter
from backend.app.core.config import settings
from backend.app.repositories.json_repository import JsonRepository


async def main() -> int:
    repo = JsonRepository()
    repo_health = repo.health_check()
    ollama_health = await OllamaAdapter().health_check()
    gemini_health = await GeminiDeveloperAdapter().health_check(live_test=False)

    print("=== LARA Local Environment Check ===")
    print(f"Environment     : {settings.ENVIRONMENT}")
    print(f"JSON Repository : {repo_health['status']} ({repo_health.get('collections_count', 0)} collections)")
    print(f"Principals      : {repo.count('principals')}")
    print(f"Knowledge Chunks: {repo.count('knowledge_chunks')}")
    print(f"Ollama URL      : {settings.OLLAMA_BASE_URL}")
    print(f"Ollama Model    : {settings.OLLAMA_MODEL}")
    print(f"Ollama Status   : {ollama_health['status']}")
    if ollama_health.get("error"):
        print(f"Ollama Note     : {ollama_health['error']}")
    print(f"Gemini Key Set  : {gemini_health['configured']} (model={settings.GEMINI_MODEL})")
    return 0 if repo_health["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
