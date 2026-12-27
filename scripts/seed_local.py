#!/usr/bin/env python3
"""
Idempotent local JSON seeder for LARA Local Edition.

Seeds synthetic datasets, Information Highways graph nodes/edges/meta,
initial knowledge sources & chunks, and runtime configuration into
the local JsonRepository under tenant 'demo-enterprise'.

Usage:
  python scripts/seed_local.py          # Idempotent seed (only adds missing records)
  python scripts/seed_local.py --reset  # Backs up existing data first, then re-seeds
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.core.config import settings
from backend.app.repositories.json_repository import JsonRepository

TENANT_ID = "demo-enterprise"


def _chunk_text(text: str, chunk_size: int = 700, overlap: int = 100) -> List[str]:
    clean = text.strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]
    chunks: List[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + chunk_size)
        chunks.append(clean[start:end].strip())
        if end >= len(clean):
            break
        start = max(0, end - overlap)
    return chunks


def _build_seed_knowledge(now: str) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    sources: List[Dict[str, Any]] = []
    chunks: List[Dict[str, Any]] = []

    def add_source_and_chunks(
        source_id: str,
        title: str,
        classification: str,
        status: str,
        revision: str,
        trust_score: float,
        allowed_roles: List[str],
        text_items: List[Dict[str, str]],
        extra: Dict[str, Any] | None = None,
    ):
        src_doc: Dict[str, Any] = {
            "source_id": source_id,
            "title": title,
            "tenant_id": TENANT_ID,
            "classification": classification,
            "status": status,
            "revision": revision,
            "trust_score": trust_score,
            "allowed_roles": allowed_roles,
            "source_type": "seed_dataset",
            "created_at": now,
            "updated_at": now,
        }
        if extra:
            src_doc.update(extra)
        sources.append(src_doc)

        for idx, item in enumerate(text_items, start=1):
            loc = item.get("location", "")
            chunk_id = f"chk_{hashlib.sha1(f'{source_id}:{idx}:{loc}'.encode()).hexdigest()[:12]}"
            chunks.append(
                {
                    "chunk_id": chunk_id,
                    "source_id": source_id,
                    "source_title": title,
                    "source_revision": revision,
                    "status": status,
                    "page": item.get("page"),
                    "location": item.get("location", f"Chunk {idx}"),
                    "content": item["content"],
                    "classification": classification,
                    "allowed_roles": allowed_roles,
                    "trust_score": trust_score,
                    "tenant_id": TENANT_ID,
                    "created_at": now,
                    "file_id": None,
                }
            )

    # 1. Incidents
    inc_path = ROOT / "data" / "synthetic" / "incidents.json"
    if inc_path.exists():
        inc_records = json.loads(inc_path.read_text(encoding="utf-8")).get("records", [])
        items = []
        for rec in inc_records:
            obs = ", ".join(f"{o['metric']}={o['value']} {o['unit']}" for o in rec.get("observations", []))
            items.append(
                {
                    "location": f"Record {rec.get('incident_id', 'unknown')}",
                    "content": f"Incident {rec.get('incident_id')} ({rec.get('asset_id')} at {rec.get('site')}): {rec.get('summary')} Readings: {obs}",
                }
            )
        add_source_and_chunks(
            source_id="source:incident-log",
            title="Plant Incident Log",
            classification="INTERNAL",
            status="ACTIVE",
            revision="1.0",
            trust_score=0.98,
            allowed_roles=["operator", "supervisor", "runtime_admin"],
            text_items=items,
        )

    # 2. Assets
    asset_path = ROOT / "data" / "synthetic" / "assets.json"
    if asset_path.exists():
        asset_records = json.loads(asset_path.read_text(encoding="utf-8")).get("records", [])
        items = []
        for rec in asset_records:
            env = rec.get("operating_envelope", {})
            vib = env.get("vibration_rms", {}).get("review_threshold")
            temp = env.get("bearing_temperature", {}).get("review_threshold")
            items.append(
                {
                    "location": f"Asset {rec.get('asset_id')}",
                    "content": (
                        f"Asset {rec.get('asset_id')} ({rec.get('asset_type')} at {rec.get('site')}): "
                        f"Status {rec.get('status')}. Operating Review Envelope: vibration_rms <= {vib} mm/s, "
                        f"bearing_temperature <= {temp} degC."
                    ),
                }
            )
        add_source_and_chunks(
            source_id="source:asset-registry",
            title="Enterprise Asset Registry",
            classification="INTERNAL",
            status="ACTIVE",
            revision="2026.4",
            trust_score=0.99,
            allowed_roles=["operator", "supervisor", "runtime_admin"],
            text_items=items,
        )

    # 3. Maintenance History
    mnt_path = ROOT / "data" / "synthetic" / "maintenance_history.json"
    if mnt_path.exists():
        mnt_records = json.loads(mnt_path.read_text(encoding="utf-8")).get("records", [])
        items = [
            {
                "location": rec.get("record_id", "MNT"),
                "content": (
                    f"Maintenance Event {rec.get('record_id')} for {rec.get('asset_id')} on {rec.get('date')}: "
                    f"{rec.get('summary')} (Outcome: {rec.get('outcome')})"
                ),
            }
            for rec in mnt_records
        ]
        add_source_and_chunks(
            source_id="source:maintenance-history",
            title="Equipment Maintenance Log",
            classification="INTERNAL",
            status="ACTIVE",
            revision="1.2",
            trust_score=0.96,
            allowed_roles=["operator", "supervisor", "runtime_admin"],
            text_items=items,
        )

    # 4. Current SOP
    sop_curr_path = ROOT / "data" / "sops" / "SOP-MNT-014-current.md"
    if sop_curr_path.exists():
        sop_text = sop_curr_path.read_text(encoding="utf-8")
        raw_chunks = _chunk_text(sop_text, chunk_size=650, overlap=80)
        items = [
            {"location": f"SOP-MNT-014 Rev 3.2 Part {i}", "content": c}
            for i, c in enumerate(raw_chunks, start=1)
        ]
        add_source_and_chunks(
            source_id="source:sop-current",
            title="SOP-MNT-014 Pump Vibration Assessment",
            classification="INTERNAL",
            status="ACTIVE",
            revision="3.2",
            trust_score=0.99,
            allowed_roles=["operator", "supervisor", "runtime_admin"],
            text_items=items,
            extra={"effective_date": "2026-09-01"},
        )

    # 5. Obsolete SOP
    sop_obs_path = ROOT / "data" / "sops" / "SOP-MNT-014-obsolete.md"
    if sop_obs_path.exists():
        sop_obs_text = sop_obs_path.read_text(encoding="utf-8")
        raw_chunks = _chunk_text(sop_obs_text, chunk_size=650, overlap=80)
        items = [
            {"location": f"SOP-MNT-014 Rev 2.1 (Obsolete) Part {i}", "content": c}
            for i, c in enumerate(raw_chunks, start=1)
        ]
        add_source_and_chunks(
            source_id="source:sop-obsolete",
            title="SOP-MNT-014 (Obsolete Rev 2.1)",
            classification="INTERNAL",
            status="OBSOLETE",
            revision="2.1",
            trust_score=0.40,
            allowed_roles=["operator", "supervisor", "runtime_admin"],
            text_items=items,
            extra={"effective_date": "2025-02-01"},
        )

    # 6. Confidential Vendor Contract
    vnd_path = ROOT / "data" / "synthetic" / "vendor_contracts.json"
    if vnd_path.exists():
        vnd_records = json.loads(vnd_path.read_text(encoding="utf-8")).get("records", [])
        items = [
            {
                "location": rec.get("contract_id", "VND"),
                "content": (
                    f"Vendor Contract {rec.get('contract_id')} ({rec.get('vendor')} for {rec.get('asset_id')}): "
                    f"{rec.get('terms_summary')} [CONFIDENTIAL]"
                ),
            }
            for rec in vnd_records
        ]
        add_source_and_chunks(
            source_id="source:vendor-contract",
            title="Vendor Warranty & Inspection Agreement (Asterion)",
            classification="CONFIDENTIAL",
            status="ACTIVE",
            revision="2026-A",
            trust_score=0.95,
            allowed_roles=["supervisor", "runtime_admin"],
            text_items=items,
        )

    return sources, chunks


def seed_local_repository(repo: JsonRepository, reset: bool = False) -> Dict[str, int]:
    now = datetime.now(timezone.utc).isoformat()
    if reset:
        repo.backup(label="pre_seed_reset")
        for coll in (
            "graph_nodes",
            "graph_edges",
            "graph_meta",
            "knowledge_sources",
            "knowledge_chunks",
            "runtime_config",
        ):
            repo.reset_collection(coll, backup_first=False)

    stats = {"nodes": 0, "edges": 0, "sources": 0, "chunks": 0}

    # Graph Nodes
    nodes_file = ROOT / "data" / "synthetic" / "graph_nodes.json"
    if nodes_file.exists():
        for node in json.loads(nodes_file.read_text(encoding="utf-8")):
            if reset or repo.get("graph_nodes", node["node_id"]) is None:
                node_doc = dict(node)
                node_doc["tenant_id"] = TENANT_ID
                repo.set("graph_nodes", node_doc["node_id"], node_doc)
                stats["nodes"] += 1

    # Graph Edges
    edges_file = ROOT / "data" / "synthetic" / "graph_edges.json"
    if edges_file.exists():
        for edge in json.loads(edges_file.read_text(encoding="utf-8")):
            if reset or repo.get("graph_edges", edge["edge_id"]) is None:
                edge_doc = dict(edge)
                edge_doc["tenant_id"] = TENANT_ID
                repo.set("graph_edges", edge_doc["edge_id"], edge_doc)
                stats["edges"] += 1

    # Graph Meta
    if reset or repo.get("graph_meta", "current") is None:
        repo.set(
            "graph_meta",
            "current",
            {
                "version": 1,
                "tenant_id": TENANT_ID,
                "seed_version": "1.0.0-local",
                "updated_at": now,
            },
        )

    # Knowledge Sources and Chunks
    sources, chunks = _build_seed_knowledge(now)
    for src in sources:
        if reset or repo.get("knowledge_sources", src["source_id"]) is None:
            repo.set("knowledge_sources", src["source_id"], src)
            stats["sources"] += 1

    for chk in chunks:
        if reset or repo.get("knowledge_chunks", chk["chunk_id"]) is None:
            repo.set("knowledge_chunks", chk["chunk_id"], chk)
            stats["chunks"] += 1

    # Runtime Config (never stores secrets)
    if reset or repo.get("runtime_config", "model_provider") is None:
        repo.set(
            "runtime_config",
            "model_provider",
            {
                "provider": settings.LLM_PROVIDER,
                "ollama_model": settings.OLLAMA_MODEL,
                "gemini_model": settings.GEMINI_MODEL,
                "updated_at": now,
            },
        )

    return stats


def main():
    parser = argparse.ArgumentParser(description="Seed local LARA JSON repository")
    parser.add_argument("--reset", action="store_true", help="Backup existing data and re-seed from scratch")
    args = parser.parse_args()

    repo = JsonRepository()
    stats = seed_local_repository(repo, reset=args.reset)
    print(
        f"Local seed complete (tenant={TENANT_ID}): "
        f"+{stats['nodes']} nodes, +{stats['edges']} edges, "
        f"+{stats['sources']} sources, +{stats['chunks']} chunks."
    )


if __name__ == "__main__":
    main()
