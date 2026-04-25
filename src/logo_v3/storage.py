from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


def slugify(value: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in value).strip("_")


def _safe_path_segment(value: str, fallback: str) -> str:
    segment = slugify(value)
    return segment if segment else fallback


def ensure_company_layout(data_root: Path, company_id: str) -> Dict[str, Path]:
    company_root = data_root / _safe_path_segment(company_id, "company")
    layout = {
        "company_root": company_root,
        "brands_root": company_root / "brands",
        "sources_root": company_root / "sources",
        "assets_root": company_root / "assets",
    }
    for path in layout.values():
        path.mkdir(parents=True, exist_ok=True)
    return layout


def ensure_brand_layout(brands_root: Path, brand_id: str) -> Dict[str, Path]:
    brand_root = brands_root / _safe_path_segment(brand_id, "brand")
    layout = {
        "brand_root": brand_root,
        "assets_root": brand_root / "assets",
        "sources_root": brand_root / "sources",
    }
    for path in layout.values():
        path.mkdir(parents=True, exist_ok=True)
    return layout


def ensure_graph_layout(data_root: Path, graph_id: str) -> Dict[str, Path]:
    graph_root = data_root / _safe_path_segment(graph_id, "graph")
    layout = {
        "graph_root": graph_root,
        "sources_root": graph_root / "sources",
        "assets_root": graph_root / "assets",
        "snapshots_root": graph_root / "snapshots",
    }
    for path in layout.values():
        path.mkdir(parents=True, exist_ok=True)
    return layout


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json_if_exists(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def brand_claim_paths(brand_root: Path) -> Dict[str, Path]:
    return {
        "verified": brand_root / "verified_claims.json",
        "candidates": brand_root / "candidate_claims.json",
        "conflicts": brand_root / "conflicts.json",
        "crawl_packets": brand_root / "crawl_packets.json",
        "crawl_summary": brand_root / "crawl_summary.json",
    }
