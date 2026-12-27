#!/usr/bin/env python3
"""End-to-end local API smoke test against running backend on 127.0.0.1:8000."""

import os
import sys
import httpx

BASE_URL = os.environ.get("LARA_BACKEND_URL", "http://127.0.0.1:8000")


def main() -> int:
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        r_live = client.get("/api/v1/health/live")
        assert r_live.status_code == 200, f"live failed: {r_live.text}"
        r_ready = client.get("/api/v1/health/ready")
        assert r_ready.status_code == 200, f"ready failed: {r_ready.text}"
        print("Health live & ready: OK", r_ready.json()["components"]["ollama"]["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
