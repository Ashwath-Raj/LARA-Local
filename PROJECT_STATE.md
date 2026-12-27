# LARA-Local project state

**Local prototype with simulated maintenance actions** · Checked 27 December 2026 on Linux

## Verification

The backend suite passed 115 tests and skipped two. All 32 frontend tests passed across six files. The TypeScript and Vite production build succeeded.

## Limitations

Tests used existing dependencies. Live Ollama and Gemini responses, multi-user operation and a complete investigation with real documents remain unverified. JSON storage assumes one server worker.

## Snapshot scope

Synthetic fixtures and setup scripts are included. Setup creates local credentials. Local uploads, credentials, logs and runtime records are excluded.
