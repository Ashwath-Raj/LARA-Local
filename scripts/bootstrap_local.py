#!/usr/bin/env python3
"""
Bootstrap local demo principals into the local JSON repository.

Creates three local demo identities on first run:
  - usr_operator_01  (Local Operator, role: operator)
  - usr_supervisor_01 (Local Supervisor, role: supervisor)
  - usr_admin_01      (Local Administrator, role: runtime_admin)

Generates random passwords on first run, hashes them with PBKDF2-HMAC-SHA256,
and prints the initial credentials ONCE in the terminal when newly created.
Never prints passwords on subsequent runs when principals already exist.
"""

import argparse
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.core.security import hash_password
from backend.app.repositories.json_repository import JsonRepository
from backend.app.services.identity import IdentityService

TENANT_ID = "demo-enterprise"

LOCAL_PRINCIPALS = [
    {
        "principal_id": "usr_operator_01",
        "display_name": "Local Operator",
        "roles": ["operator"],
        "attributes": {
            "department": "operations",
            "clearance": "internal",
            "project": "plant-alpha",
            "employment_status": "active",
        },
    },
    {
        "principal_id": "usr_supervisor_01",
        "display_name": "Local Supervisor",
        "roles": ["supervisor"],
        "attributes": {
            "department": "operations",
            "clearance": "confidential",
            "project": "plant-alpha",
            "employment_status": "active",
        },
    },
    {
        "principal_id": "usr_admin_01",
        "display_name": "Local Administrator",
        "roles": ["runtime_admin"],
        "attributes": {
            "department": "platform",
            "clearance": "restricted",
            "project": "platform",
            "employment_status": "active",
        },
    },
]


def bootstrap_local_principals(repo: JsonRepository, force_reset: bool = False) -> list[dict]:
    if force_reset:
        repo.backup(label="pre_bootstrap_reset")

    identity_svc = IdentityService(repo=repo)
    created_credentials = []

    for spec in LOCAL_PRINCIPALS:
        existing = repo.get("principals", spec["principal_id"])
        if existing and existing.get("password_hash") and not force_reset:
            continue

        raw_password = secrets.token_urlsafe(12)
        pw_hash = hash_password(raw_password)
        result = identity_svc.bootstrap_principal(
            principal_id=spec["principal_id"],
            display_name=spec["display_name"],
            roles=spec["roles"],
            attributes=spec["attributes"],
            password_hash=pw_hash,
            tenant_id=TENANT_ID,
            force_reset=force_reset,
            actor="system:bootstrap_local",
        )
        if result["status"] in ("created", "reset"):
            created_credentials.append(
                {
                    "principal_id": spec["principal_id"],
                    "display_name": spec["display_name"],
                    "role": spec["roles"][0],
                    "password": raw_password,
                }
            )

    return created_credentials


def main():
    parser = argparse.ArgumentParser(description="Bootstrap local LARA demo identities")
    parser.add_argument("--reset", action="store_true", help="Backup and regenerate local demo passwords")
    args = parser.parse_args()

    repo = JsonRepository()
    created = bootstrap_local_principals(repo, force_reset=args.reset)

    if created:
        print("\n=== LARA LOCAL INITIAL CREDENTIALS (SAVE THESE — SHOWN ONCE) ===")
        for cred in created:
            print(
                f"  {cred['display_name']} ({cred['role']}): "
                f"principal_id={cred['principal_id']}  password={cred['password']}"
            )
        print("=================================================================\n")
    else:
        print("Local demo principals already initialized (credentials retained).")


if __name__ == "__main__":
    main()
