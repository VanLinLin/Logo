from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from .claims import (
    build_review_packet_from_layers,
    extract_claims_from_packet,
    extract_claims_from_v1_brand_record,
    first_claim_value,
    make_claim,
    route_claims,
)
from .graph import BrandGraphBuilder
from .graph_verification import GraphVerifier
from .knowledge_pack import KnowledgePackBuilder
from .models import BrandRegistryItem, BrandRelationship, CompanySeed, EvidenceRecord, SelectedSource
from .official_crawl import crawl_official_site
from .planner import build_brand_research_plan, build_company_queries
from .ranking import score_candidates, select_sources
from .retrieval import retrieve_candidates, search_duckduckgo, search_wikipedia
from .runtime import ensure_local_crawl4ai_path, logo_python, logo_v1_root
from .storage import brand_claim_paths, ensure_brand_layout, ensure_company_layout, write_json


class CompanyBrandKnowledgePipeline:
    """
    V3 pipeline built around:

    1. company / brand-family discovery
    2. multi-query candidate URL retrieval
    3. candidate scoring and source selection
    4. targeted deep research using the mature v1 brand fetcher where possible
    5. evidence-backed company knowledge packaging
    """

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root
        self.data_root = repo_root / "data" / "companies"

    def load_seed(self, seed_path: Path) -> CompanySeed:
        payload = json.loads(seed_path.read_text(encoding="utf-8"))
        return CompanySeed(**payload)

    def init_company_workspace(self, seed: CompanySeed) -> Dict[str, Any]:
        layout = ensure_company_layout(self.data_root, seed.company_id)
        ensure_local_crawl4ai_path()

        company_payload = {
            "schema_version": "logo_schema_v2_company_core",
            "company_entity": {
                "company_id": seed.company_id,
                "canonical_name": seed.company_name,
                "display_name": seed.company_name,
                "wikidata_id": seed.wikidata_id,
                "wikipedia_title": seed.wikipedia_title,
                "official_websites": seed.official_websites,
                "company_summary": None,
                "review": {
                    "status": "seeded",
                    "confidence": None,
                },
            },
        }

        registry_items = [
            BrandRegistryItem(
                brand_id=self._brand_id_from_name(name),
                company_id=seed.company_id,
                canonical_name=name,
                display_name=name,
                brand_type="priority_brand",
                status="seeded",
                relationship_hint="owns_brand",
                discovery_notes="Priority brand provided by seed input.",
            )
            for name in seed.priority_brands
        ]

        relationships = [
            BrandRelationship(
                relationship_id=f"{seed.company_id}__owns_brand__{item.brand_id}",
                source_entity_id=seed.company_id,
                target_entity_id=item.brand_id,
                relationship_type="owns_brand",
                confidence=0.95,
                status="seeded",
            )
            for item in registry_items
        ]

        crawl_manifest = {
            "company_id": seed.company_id,
            "crawler_stack": {
                "primary": "crawl4ai",
                "fallback": "scrapling",
                "firecrawl_enabled": False,
            },
            "planned_stages": [
                "company_registry_discovery",
                "brand_research_planning",
                "candidate_url_retrieval",
                "candidate_scoring_and_selection",
                "deep_research_fetch",
                "evidence_packaging",
            ],
            "seed_sources": [
                {
                    "kind": "official_website",
                    "url": url,
                }
                for url in seed.official_websites
            ],
        }
        if seed.wikipedia_title:
            crawl_manifest["seed_sources"].append(
                {
                    "kind": "wikipedia",
                    "url": f"https://en.wikipedia.org/wiki/{seed.wikipedia_title}",
                }
            )

        write_json(layout["company_root"] / "company.json", company_payload)
        write_json(layout["company_root"] / "brand_registry.json", [item.to_dict() for item in registry_items])
        write_json(layout["company_root"] / "relationships.json", [item.to_dict() for item in relationships])
        write_json(layout["company_root"] / "crawl_manifest.json", crawl_manifest)
        return {
            "company_root": str(layout["company_root"]),
            "brand_registry_count": len(registry_items),
            "relationship_count": len(relationships),
        }

    def plan_company_research(self, seed: CompanySeed) -> Dict[str, Any]:
        search_queries = build_company_queries(seed.company_name)
        if seed.priority_brands:
            for brand in seed.priority_brands:
                search_queries.extend(
                    [
                        f"{brand} brand history",
                        f"{brand} founding purpose",
                        f"{brand} logo history",
                        f"{brand} official",
                    ]
                )

        return {
            "company_id": seed.company_id,
            "seed": seed.to_dict(),
            "primary_backend": "crawl4ai",
            "fallback_backend": "scrapling",
            "research_tasks": [
                "discover_company_brand_registry",
                "build_brand_query_plan",
                "retrieve_candidate_urls",
                "rank_and_select_sources",
                "collect_brand_history_sources",
                "collect_brand_origin_sources",
                "collect_logo_history_sources",
                "build_evidence_records",
            ],
            "search_queries": search_queries,
        }

    def run_company_pipeline(self, seed: CompanySeed, *, max_brands: Optional[int] = None) -> Dict[str, Any]:
        layout = ensure_company_layout(self.data_root, seed.company_id)
        self.init_company_workspace(seed)

        registry_items, relationships = self._discover_brand_registry(seed)
        if max_brands is not None:
            registry_items = registry_items[:max_brands]
            allowed_ids = {item.brand_id for item in registry_items}
            relationships = [item for item in relationships if item.target_entity_id in allowed_ids]

        write_json(layout["company_root"] / "brand_registry.json", [item.to_dict() for item in registry_items])
        write_json(layout["company_root"] / "relationships.json", [item.to_dict() for item in relationships])

        brand_runs: List[Dict[str, Any]] = []
        for item in registry_items:
            brand_runs.append(self._run_brand_deep_research(seed, layout, item))

        company_summary = {
            "schema_version": "logo_schema_v2_company_knowledge",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "company_id": seed.company_id,
            "company_name": seed.company_name,
            "brand_count": len(registry_items),
            "brands_succeeded": sum(1 for item in brand_runs if item.get("status") in {"ok", "partial"}),
            "brands_failed": sum(1 for item in brand_runs if item.get("status") == "failed"),
            "brands": brand_runs,
        }
        write_json(layout["company_root"] / "company_knowledge.json", company_summary)
        return company_summary

    def run_graph_pipeline(
        self,
        seed: CompanySeed,
        *,
        max_brands: Optional[int] = None,
        refresh_company: bool = False,
    ) -> Dict[str, Any]:
        company_root = ensure_company_layout(self.data_root, seed.company_id)["company_root"]
        if refresh_company or not (company_root / "company_knowledge.json").exists():
            self.run_company_pipeline(seed, max_brands=max_brands)
        return BrandGraphBuilder(self.repo_root).build_from_company_workspace(seed)

    def verify_graph_pipeline(
        self,
        seed: CompanySeed,
        *,
        limit: Optional[int] = None,
        entity_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        return GraphVerifier(self.repo_root).verify_graph(seed, limit=limit, entity_ids=entity_ids)

    def build_knowledge_pack_pipeline(self, seed: CompanySeed) -> Dict[str, Any]:
        return KnowledgePackBuilder(self.repo_root).build(seed)

    def _discover_brand_registry(self, seed: CompanySeed) -> tuple[List[BrandRegistryItem], List[BrandRelationship]]:
        registry: Dict[str, BrandRegistryItem] = {}
        relationships: Dict[str, BrandRelationship] = {}

        related_entities = self._query_related_wikidata_entities(seed.wikidata_id) if seed.wikidata_id else []
        for entity in related_entities:
            item = BrandRegistryItem(
                brand_id=self._brand_id_from_name(entity["label"]),
                company_id=seed.company_id,
                canonical_name=entity["label"],
                display_name=entity["label"],
                brand_type=entity["brand_type"],
                status="discovered",
                relationship_hint=entity["relationship_type"],
                official_websites=entity.get("official_websites", []),
                discovery_notes=entity.get("description"),
                source_refs=[entity["wikidata_id"]],
            )
            registry[item.brand_id] = item
            relationship = BrandRelationship(
                relationship_id=f"{seed.company_id}__{entity['relationship_type']}__{item.brand_id}",
                source_entity_id=seed.company_id,
                target_entity_id=item.brand_id,
                relationship_type=entity["relationship_type"],
                confidence=0.8,
                status="discovered",
                source_refs=[entity["wikidata_id"]],
            )
            relationships[relationship.relationship_id] = relationship

        for name in seed.priority_brands:
            brand_id = self._brand_id_from_name(name)
            item = registry.get(brand_id)
            if item is None:
                item = BrandRegistryItem(
                    brand_id=brand_id,
                    company_id=seed.company_id,
                    canonical_name=name,
                    display_name=name,
                    brand_type="priority_brand",
                    status="seeded",
                    relationship_hint="owns_brand",
                    discovery_notes="Priority brand provided by seed input.",
                )
                registry[brand_id] = item
            else:
                item.status = "seeded_and_discovered"
                item.brand_type = "priority_brand"

            relationship = BrandRelationship(
                relationship_id=f"{seed.company_id}__owns_brand__{item.brand_id}",
                source_entity_id=seed.company_id,
                target_entity_id=item.brand_id,
                relationship_type="owns_brand",
                confidence=0.95,
                status="seeded",
                source_refs=item.source_refs,
            )
            relationships[relationship.relationship_id] = relationship

        ordered_items = sorted(
            registry.values(),
            key=lambda item: (
                0 if item.display_name in seed.priority_brands else 1,
                item.display_name.lower(),
            ),
        )
        ordered_relationships = sorted(
            relationships.values(),
            key=lambda item: (item.relationship_type, item.target_entity_id),
        )
        return ordered_items, ordered_relationships

    def _run_brand_deep_research(
        self,
        seed: CompanySeed,
        company_layout: Dict[str, Path],
        brand_item: BrandRegistryItem,
    ) -> Dict[str, Any]:
        brand_layout = ensure_brand_layout(company_layout["brands_root"], brand_item.brand_id)
        entity = self._resolve_brand_entity(brand_item.display_name, brand_item.source_refs)
        research_plan = build_brand_research_plan(seed.company_name, brand_item, entity)

        candidates = retrieve_candidates(
            research_plan,
            entity.get("official_websites", []),
            entity.get("wikipedia_title"),
        )
        scored_candidates = score_candidates(
            candidates,
            [self._netloc(url) for url in entity.get("official_websites", []) if url],
        )
        selected_sources = select_sources(scored_candidates)

        write_json(brand_layout["brand_root"] / "research_plan.json", research_plan)
        write_json(brand_layout["brand_root"] / "url_candidates.json", [item.to_dict() for item in scored_candidates])
        write_json(brand_layout["brand_root"] / "selected_sources.json", [item.to_dict() for item in selected_sources])

        selected_official = self._selected_source_url(selected_sources, "official_home")
        selected_wikipedia = self._selected_source_url(selected_sources, "wikipedia")
        selected_logo_history = self._selected_source_url(selected_sources, "logo_history")
        source_packets = self._collect_source_packets(
            brand_layout["sources_root"],
            entity.get("official_websites", []),
            selected_sources,
        )

        if selected_official and selected_official not in entity.get("official_websites", []):
            entity["official_websites"] = [selected_official, *entity.get("official_websites", [])]
        if not entity.get("wikipedia_title") and selected_wikipedia:
            entity["wikipedia_title"] = self._extract_wikipedia_title_from_url(selected_wikipedia)

        official_crawl_result = self._crawl_selected_official_site(selected_official)
        crawl_packets = official_crawl_result.get("retained_pages", [])
        claim_paths = brand_claim_paths(brand_layout["brand_root"])
        write_json(claim_paths["crawl_packets"], crawl_packets)
        write_json(
            claim_paths["crawl_summary"],
            {
                "root_url": official_crawl_result.get("root_url"),
                "backend": official_crawl_result.get("backend"),
                "backend_notes": official_crawl_result.get("backend_notes", []),
                "retained_count": official_crawl_result.get("retained_count", 0),
                "dropped_count": official_crawl_result.get("dropped_count", 0),
                "max_depth": official_crawl_result.get("max_depth"),
                "max_pages": official_crawl_result.get("max_pages"),
                "max_fetches": official_crawl_result.get("max_fetches"),
                "fetched_count": official_crawl_result.get("fetched_count"),
            },
        )

        batch_entry = {
            "brand": brand_item.display_name,
            "wikidata_id": entity.get("wikidata_id"),
            "wikipedia_title": entity.get("wikipedia_title"),
        }
        if selected_logo_history:
            batch_entry["logo_history_urls"] = [selected_logo_history]

        batch_path = brand_layout["brand_root"] / "brand_batch.json"
        output_path = brand_layout["brand_root"] / "brand_core_v1.json"
        data_root = brand_layout["brand_root"] / "brand_data"
        write_json(batch_path, [batch_entry])

        command = [
            str(logo_python()),
            str(logo_v1_root() / "brand_data_fetcher.py"),
            "--batch",
            str(batch_path),
            "--mode",
            "strict",
            "--logo-parser",
            "auto",
            "--data-root",
            str(data_root),
            "--output",
            str(output_path),
        ]
        env = {
            **dict(os.environ),
            "PYTHONPATH": f"{logo_v1_root()}:{logo_v1_root() / 'crawl4ai'}",
        }

        proc: Optional[subprocess.CompletedProcess[str]] = None
        brand_record: Optional[Dict[str, Any]] = None
        can_run_v1 = bool(entity.get("wikipedia_title") and selected_logo_history)
        if can_run_v1:
            proc = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=420,
                env=env,
            )
            write_json(
                brand_layout["brand_root"] / "command_log.json",
                {
                    "command": command,
                    "returncode": proc.returncode,
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                },
            )
            if output_path.exists():
                payload = json.loads(output_path.read_text(encoding="utf-8"))
                if isinstance(payload, list) and payload:
                    brand_record = payload[0]
                elif isinstance(payload, dict):
                    brand_record = payload
        else:
            write_json(
                brand_layout["brand_root"] / "command_log.json",
                {
                    "command": command,
                    "returncode": None,
                    "stdout": "",
                    "stderr": "Skipped v1 deep fetch because no reliable Wikipedia title or logo-history source was found.",
                },
            )

        history_timeline = self._build_history_timeline(
            (brand_record or {}).get("timeline_events", []),
            [*source_packets, *crawl_packets],
        )
        layered_claims = self._build_layered_claims(
            brand_item=brand_item,
            entity=entity,
            brand_record=brand_record,
            selected_sources=selected_sources,
            source_packets=source_packets,
            crawl_packets=crawl_packets,
        )
        write_json(claim_paths["verified"], layered_claims["verified_claims"])
        write_json(claim_paths["candidates"], layered_claims["candidate_claims"])
        write_json(claim_paths["conflicts"], layered_claims["conflicts"])

        narrative = self._build_brand_narrative(
            brand_item=brand_item,
            entity=entity,
            brand_record=brand_record,
            selected_sources=selected_sources,
            source_packets=[*source_packets, *crawl_packets],
            history_timeline=history_timeline,
            layered_claims=layered_claims,
        )
        evidence = self._build_evidence_records(
            brand_item=brand_item,
            entity=entity,
            brand_record=brand_record,
            narrative=narrative,
            selected_sources=selected_sources,
            source_packets=[*source_packets, *crawl_packets],
        )
        brand_profile = self._build_brand_profile(brand_item, entity, brand_record, selected_sources)

        write_json(brand_layout["brand_root"] / "brand_entity_resolution.json", entity)
        write_json(brand_layout["brand_root"] / "brand_profile.json", brand_profile)
        write_json(brand_layout["brand_root"] / "brand_narrative.json", narrative)
        write_json(brand_layout["brand_root"] / "evidence.json", [item.to_dict() for item in evidence])

        status = "ok" if brand_record and brand_record.get("matched") else "failed"
        if proc is not None and proc.returncode != 0:
            status = "failed"
        if brand_record is None and (narrative.get("origin_story_summary") or selected_sources):
            status = "partial"

        review_packet = self._build_review_packet(
            brand_item=brand_item,
            entity=entity,
            brand_record=brand_record,
            narrative=narrative,
            selected_sources=selected_sources,
            source_packets=[*source_packets, *crawl_packets],
            history_timeline=history_timeline,
            status=status,
            layered_claims=layered_claims,
            crawl_summary=official_crawl_result,
        )
        write_json(brand_layout["brand_root"] / "review_packet.json", review_packet)

        return {
            "brand_id": brand_item.brand_id,
            "display_name": brand_item.display_name,
            "wikidata_id": entity.get("wikidata_id"),
            "wikipedia_title": entity.get("wikipedia_title"),
            "logo_history_url": selected_logo_history,
            "status": status,
            "output_path": str(output_path),
            "brand_root": str(brand_layout["brand_root"]),
            "matched": bool(brand_record and brand_record.get("matched")),
            "selected_sources": [item.to_dict() for item in selected_sources],
            "review_packet_path": str(brand_layout["brand_root"] / "review_packet.json"),
            "error": None if status in {"ok", "partial"} else self._extract_error(brand_record, proc),
        }

    def _resolve_brand_entity(self, brand_name: str, source_refs: List[str]) -> Dict[str, Any]:
        for ref in source_refs:
            if ref.startswith("Q"):
                snapshot = self._fetch_wikidata_entity_snapshot(ref)
                snapshot["wikidata_id"] = ref
                snapshot["wikipedia_title"] = snapshot.get("wikipedia_title") or self._discover_wikipedia_title(brand_name)
                return snapshot

        search_results = self._search_wikidata_entities(brand_name)
        for item in search_results:
            label = (item.get("label") or "").lower()
            if label == brand_name.lower():
                snapshot = self._fetch_wikidata_entity_snapshot(item["id"])
                snapshot["wikidata_id"] = item["id"]
                snapshot["wikipedia_title"] = snapshot.get("wikipedia_title") or self._discover_wikipedia_title(brand_name)
                return snapshot

        if search_results:
            snapshot = self._fetch_wikidata_entity_snapshot(search_results[0]["id"])
            snapshot["wikidata_id"] = search_results[0]["id"]
            snapshot["wikipedia_title"] = snapshot.get("wikipedia_title") or self._discover_wikipedia_title(brand_name)
            return snapshot

        return {
            "wikidata_id": None,
            "canonical_name": brand_name,
            "description": None,
            "wikipedia_title": self._discover_wikipedia_title(brand_name),
            "official_websites": [],
        }

    def _query_related_wikidata_entities(self, company_wikidata_id: Optional[str]) -> List[Dict[str, Any]]:
        if not company_wikidata_id:
            return []
        query = f"""
SELECT DISTINCT ?child ?childLabel ?childDescription ?website WHERE {{
  VALUES ?company {{ wd:{company_wikidata_id} }}
  {{
    ?company wdt:P355 ?child .
    BIND("owns_brand" AS ?relation)
  }}
  UNION
  {{
    ?child wdt:P749 ?company .
    BIND("subsidiary_of" AS ?relation)
  }}
  OPTIONAL {{ ?child wdt:P856 ?website }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}
"""
        response = requests.get(
            "https://query.wikidata.org/sparql",
            params={"query": query, "format": "json"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=60,
        )
        response.raise_for_status()
        grouped: Dict[str, Dict[str, Any]] = {}
        for row in response.json()["results"]["bindings"]:
            qid = row["child"]["value"].rsplit("/", 1)[-1]
            item = grouped.setdefault(
                qid,
                {
                    "wikidata_id": qid,
                    "label": row.get("childLabel", {}).get("value") or qid,
                    "description": row.get("childDescription", {}).get("value"),
                    "relationship_type": "owns_brand",
                    "brand_type": self._classify_brand_type(row.get("childDescription", {}).get("value")),
                    "official_websites": [],
                },
            )
            website = row.get("website", {}).get("value")
            if website and website not in item["official_websites"]:
                item["official_websites"].append(website)
        return list(grouped.values())

    def _search_wikidata_entities(self, search_text: str) -> List[Dict[str, Any]]:
        response = requests.get(
            "https://www.wikidata.org/w/api.php",
            params={
                "action": "wbsearchentities",
                "format": "json",
                "language": "en",
                "type": "item",
                "search": search_text,
            },
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )
        response.raise_for_status()
        return response.json().get("search", [])

    def _fetch_wikidata_entity_snapshot(self, wikidata_id: str) -> Dict[str, Any]:
        response = requests.get(
            "https://www.wikidata.org/w/api.php",
            params={
                "action": "wbgetentities",
                "format": "json",
                "ids": wikidata_id,
                "props": "labels|descriptions|sitelinks|claims",
            },
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=60,
        )
        response.raise_for_status()
        entity = response.json()["entities"][wikidata_id]

        official_websites: List[str] = []
        for claim in entity.get("claims", {}).get("P856", []):
            datavalue = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(datavalue, str) and datavalue not in official_websites:
                official_websites.append(datavalue)

        return {
            "canonical_name": entity.get("labels", {}).get("en", {}).get("value"),
            "description": entity.get("descriptions", {}).get("en", {}).get("value"),
            "wikipedia_title": entity.get("sitelinks", {}).get("enwiki", {}).get("title"),
            "official_websites": official_websites,
        }

    def _build_brand_profile(
        self,
        brand_item: BrandRegistryItem,
        entity: Dict[str, Any],
        brand_record: Optional[Dict[str, Any]],
        selected_sources: List[SelectedSource],
    ) -> Dict[str, Any]:
        brand_entity = (brand_record or {}).get("brand_entity", {})
        return {
            "brand_id": brand_item.brand_id,
            "company_id": brand_item.company_id,
            "display_name": brand_item.display_name,
            "canonical_name": (
                brand_entity.get("canonical_name")
                or entity.get("canonical_name")
                or brand_item.canonical_name
            ),
            "brand_type": brand_item.brand_type,
            "wikidata_id": entity.get("wikidata_id"),
            "wikipedia_title": entity.get("wikipedia_title"),
            "official_websites": (
                brand_entity.get("brand_identity", {}).get("official_websites")
                or entity.get("official_websites", [])
            ),
            "description": entity.get("description"),
            "selected_primary_sources": [item.to_dict() for item in selected_sources],
            "matched": bool(brand_record and brand_record.get("matched")),
        }

    def _crawl_selected_official_site(self, selected_official: Optional[str]) -> Dict[str, Any]:
        if not selected_official:
            return {
                "root_url": None,
                "backend": "skipped",
                "backend_notes": ["no_official_home"],
                "retained_pages": [],
                "dropped_pages": [],
                "retained_count": 0,
                "dropped_count": 0,
                "max_depth": 0,
                "max_pages": 0,
                "max_fetches": 0,
                "fetched_count": 0,
            }
        max_depth = 2
        max_pages = 8
        try:
            return crawl_official_site(selected_official, max_depth=max_depth, max_pages=max_pages)
        except Exception as exc:
            return {
                "root_url": selected_official,
                "backend": "failed",
                "backend_notes": [str(exc)],
                "retained_pages": [],
                "dropped_pages": [],
                "retained_count": 0,
                "dropped_count": 0,
                "max_depth": max_depth,
                "max_pages": max_pages,
                "max_fetches": max_pages * 2,
                "fetched_count": 0,
            }

    def _build_layered_claims(
        self,
        *,
        brand_item: BrandRegistryItem,
        entity: Dict[str, Any],
        brand_record: Optional[Dict[str, Any]],
        selected_sources: List[SelectedSource],
        source_packets: List[Dict[str, Any]],
        crawl_packets: List[Dict[str, Any]],
    ) -> Dict[str, List[Dict[str, Any]]]:
        claims: List[Dict[str, Any]] = []
        for website in entity.get("official_websites", []):
            claims.append(
                make_claim(
                    brand_id=brand_item.brand_id,
                    field_name="official_website",
                    value=website,
                    claim_type="identity",
                    source_url=website,
                    source_type="official",
                    source_tier="official",
                    evidence_text=website,
                    confidence=0.8,
                )
            )

        wikipedia_title = entity.get("wikipedia_title")
        if wikipedia_title:
            source_tier = "verified_seed" if self._title_matches_brand(brand_item.display_name, wikipedia_title) else "review"
            claims.append(
                make_claim(
                    brand_id=brand_item.brand_id,
                    field_name="wikipedia_title",
                    value=wikipedia_title,
                    claim_type="identity",
                    source_url=f"https://en.wikipedia.org/wiki/{wikipedia_title}",
                    source_type="wikipedia",
                    source_tier=source_tier,
                    evidence_text=wikipedia_title,
                    confidence=0.7 if source_tier == "verified_seed" else 0.35,
                )
            )

        for source in selected_sources:
            if source.role == "logo_history":
                claims.append(
                    make_claim(
                        brand_id=brand_item.brand_id,
                        field_name="logo_history_source",
                        value=source.url,
                        claim_type="source",
                        source_url=source.url,
                        source_type=source.source_type,
                        source_tier="review",
                        evidence_text=source.title,
                        confidence=source.score / 20.0 if source.score else 0.45,
                    )
                )

        for packet in [*source_packets, *crawl_packets]:
            claims.extend(extract_claims_from_packet(brand_item.brand_id, packet))
        claims.extend(extract_claims_from_v1_brand_record(brand_item.brand_id, brand_record))

        return route_claims(claims, [], [])

    def _build_brand_narrative(
        self,
        *,
        brand_item: BrandRegistryItem,
        entity: Dict[str, Any],
        brand_record: Optional[Dict[str, Any]],
        selected_sources: List[SelectedSource],
        source_packets: List[Dict[str, Any]],
        history_timeline: List[Dict[str, Any]],
        layered_claims: Dict[str, List[Dict[str, Any]]],
    ) -> Dict[str, Any]:
        brand_entity = (brand_record or {}).get("brand_entity", {})
        history = brand_entity.get("history", {})
        source_trace = brand_entity.get("source_trace", {})

        official_page_summary = self._best_packet_summary(source_packets, preferred_roles={"official_home", "official_about", "official_history"})
        contextual_summary = self._best_packet_summary(source_packets, preferred_roles={"founding_purpose", "brand_overview", "acquisition_context"})
        claim_origin = first_claim_value(layered_claims.get("candidate_claims", []), layered_claims.get("verified_claims", []), "origin_summary")
        origin_story = history.get("brand_summary") or claim_origin or contextual_summary or official_page_summary or entity.get("description")
        founding_purpose = history.get("growth_story_summary") or contextual_summary or official_page_summary or history.get("brand_summary")

        return {
            "brand_id": brand_item.brand_id,
            "origin_story_summary": origin_story,
            "founding_purpose_summary": founding_purpose,
            "mission_or_positioning_summary": entity.get("description") or official_page_summary or contextual_summary,
            "history_timeline": history_timeline,
            "key_milestones": history.get("key_milestones", []) or history_timeline[:5],
            "narrative_sources": [
                source_trace.get("selected_wikipedia_url"),
                *[item.url for item in selected_sources],
            ],
            "review": {
                "status": "auto_generated",
                "confidence": 0.6 if brand_record and brand_record.get("matched") else 0.45,
            },
        }

    def _build_evidence_records(
        self,
        *,
        brand_item: BrandRegistryItem,
        entity: Dict[str, Any],
        brand_record: Optional[Dict[str, Any]],
        narrative: Dict[str, Any],
        selected_sources: List[SelectedSource],
        source_packets: List[Dict[str, Any]],
    ) -> List[EvidenceRecord]:
        records: List[EvidenceRecord] = []
        source_trace = ((brand_record or {}).get("brand_entity") or {}).get("source_trace", {})
        wikipedia_url = source_trace.get("selected_wikipedia_url")
        if wikipedia_url and narrative.get("origin_story_summary"):
            records.append(
                EvidenceRecord(
                    evidence_id=f"{brand_item.brand_id}__origin_story_summary__wikipedia",
                    entity_type="brand_narrative",
                    entity_id=brand_item.brand_id,
                    field_path="origin_story_summary",
                    claim_text=narrative["origin_story_summary"],
                    source_id="wikipedia",
                    evidence_text=narrative["origin_story_summary"],
                    evidence_locator=wikipedia_url,
                    confidence=0.7,
                    verification_status="auto",
                )
            )

        for site in entity.get("official_websites", []):
            records.append(
                EvidenceRecord(
                    evidence_id=f"{brand_item.brand_id}__official_website__{self._brand_id_from_name(site)}",
                    entity_type="brand_entity",
                    entity_id=brand_item.brand_id,
                    field_path="official_websites",
                    claim_text=site,
                    source_id="resolved_official_website",
                    evidence_text=site,
                    evidence_locator=site,
                    confidence=0.8,
                    verification_status="auto",
                )
            )

        for source in selected_sources:
            records.append(
                EvidenceRecord(
                    evidence_id=f"{brand_item.brand_id}__selected_source__{self._brand_id_from_name(source.role)}__{self._brand_id_from_name(source.url)}",
                    entity_type="brand_source_selection",
                    entity_id=brand_item.brand_id,
                    field_path=f"selected_sources.{source.role}",
                    claim_text=source.url,
                    source_id=source.source_type,
                    evidence_text=source.title,
                    evidence_locator=source.url,
                    confidence=source.score / 20.0 if source.score else None,
                    verification_status=source.trust_policy,
                )
            )
        for packet in source_packets:
            summary = packet.get("summary")
            locator = packet.get("url")
            if not summary or not locator:
                continue
            records.append(
                EvidenceRecord(
                    evidence_id=f"{brand_item.brand_id}__source_packet__{self._brand_id_from_name(locator)}",
                    entity_type="brand_source_packet",
                    entity_id=brand_item.brand_id,
                    field_path=f"source_packets.{packet.get('role')}.summary",
                    claim_text=summary,
                    source_id=packet.get("source_type") or "unknown",
                    evidence_text=summary,
                    evidence_locator=locator,
                    confidence=packet.get("score", 0.0) / 20.0 if packet.get("score") else 0.45,
                    verification_status=packet.get("trust_policy") or "review",
                )
            )
        return records

    def _extract_error(
        self,
        brand_record: Optional[Dict[str, Any]],
        proc: Optional[subprocess.CompletedProcess[str]],
    ) -> Optional[str]:
        if brand_record and brand_record.get("error"):
            return str(brand_record["error"])
        if proc is None:
            return None
        stderr = (proc.stderr or "").strip()
        if stderr:
            return stderr.splitlines()[-1]
        return None

    def _discover_wikipedia_title(self, brand_name: str) -> Optional[str]:
        queries = [f"{brand_name} wikipedia"]
        if brand_name.lower().endswith(" brand"):
            base = brand_name[:-6].strip()
            queries.extend([f"{base} wikipedia", f"Air {base} wikipedia"])
        for alias_query in queries:
            readable = alias_query.replace(" wikipedia", "")
            for item in search_wikipedia(readable):
                if "en.wikipedia.org/wiki/" in item["url"]:
                    title = self._extract_wikipedia_title_from_url(item["url"])
                    if title and self._title_matches_brand(brand_name, title):
                        return title
        for query in queries:
            for item in search_duckduckgo(query):
                url = item["url"]
                if "en.wikipedia.org/wiki/" not in url:
                    continue
                title = self._extract_wikipedia_title_from_url(url)
                if title and self._title_matches_brand(brand_name, title):
                    return title
        return None

    def _extract_wikipedia_title_from_url(self, url: str) -> Optional[str]:
        if "/wiki/" not in url:
            return None
        title = url.split("/wiki/", 1)[1]
        return title.replace("%28", "(").replace("%29", ")").replace("%2C", ",")

    def _selected_source_url(self, selected_sources: List[SelectedSource], role: str) -> Optional[str]:
        for source in selected_sources:
            if source.role == role:
                return source.url
        return None

    def _title_matches_brand(self, brand_name: str, title: str) -> bool:
        brand_tokens = {
            token
            for token in self._normalize_title_tokens(brand_name)
            if len(token) >= 3
        }
        title_tokens = set(self._normalize_title_tokens(title))
        if not brand_tokens:
            return False
        return bool(brand_tokens & title_tokens)

    def _collect_source_packets(
        self,
        sources_root: Path,
        official_websites: List[str],
        selected_sources: List[SelectedSource],
    ) -> List[Dict[str, Any]]:
        packet_inputs: List[Tuple[str, str, str, str, float, str]] = []
        seen_urls = set()

        for source in selected_sources:
            if source.url in seen_urls:
                continue
            seen_urls.add(source.url)
            packet_inputs.append(
                (
                    source.role,
                    source.url,
                    source.source_type,
                    source.trust_policy,
                    source.score,
                    source.title,
                )
            )

        for url in official_websites:
            if url in seen_urls:
                continue
            seen_urls.add(url)
            packet_inputs.append(("official_home", url, "official", "allow", 0.0, "Official website"))

        packets: List[Dict[str, Any]] = []
        for role, url, source_type, trust_policy, score, title in packet_inputs:
            packet = self._extract_source_packet(
                role=role,
                url=url,
                source_type=source_type,
                trust_policy=trust_policy,
                score=score,
                default_title=title,
            )
            if packet is None:
                continue
            packets.append(packet)
            filename = f"{len(packets):02d}_{self._brand_id_from_name(role)}_{self._brand_id_from_name(url)[:80]}.json"
            write_json(sources_root / filename, packet)

        return packets

    def _extract_source_packet(
        self,
        *,
        role: str,
        url: str,
        source_type: str,
        trust_policy: str,
        score: float,
        default_title: str,
    ) -> Optional[Dict[str, Any]]:
        try:
            response = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=30,
            )
            response.raise_for_status()
        except requests.RequestException:
            return None

        soup = BeautifulSoup(response.text, "html.parser")
        title = " ".join((soup.title.get_text(" ", strip=True) if soup.title else default_title).split()) or default_title
        meta_description = self._extract_meta_description(soup)
        headings = self._extract_headings(soup)
        paragraphs = self._extract_paragraphs(soup)
        summary = self._build_packet_summary(role, title, meta_description, paragraphs, headings)
        timeline_candidates = self._extract_timeline_candidates(url, headings, paragraphs)

        return {
            "role": role,
            "url": url,
            "source_type": source_type,
            "trust_policy": trust_policy,
            "score": score,
            "title": title,
            "meta_description": meta_description,
            "headings": headings[:8],
            "summary": summary,
            "paragraphs": paragraphs[:6],
            "timeline_candidates": timeline_candidates[:8],
            "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    def _extract_headings(self, soup: BeautifulSoup) -> List[str]:
        headings: List[str] = []
        seen = set()
        for node in soup.select("main h1, main h2, main h3, article h1, article h2, article h3, h1, h2, h3"):
            text = " ".join(node.get_text(" ", strip=True).split())
            if len(text) < 3:
                continue
            lowered = text.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            headings.append(text)
            if len(headings) >= 10:
                break
        return headings

    def _extract_meta_description(self, soup: BeautifulSoup) -> Optional[str]:
        for key, attr in (
            ("description", "name"),
            ("og:description", "property"),
            ("twitter:description", "name"),
        ):
            node = soup.find("meta", attrs={attr: key})
            content = " ".join((node.get("content") or "").split()) if node else ""
            if len(content) >= 30:
                return content
        return None

    def _build_packet_summary(
        self,
        role: str,
        title: str,
        meta_description: Optional[str],
        paragraphs: List[str],
        headings: List[str],
    ) -> Optional[str]:
        paragraph_summary = " ".join(paragraphs[:3]).strip()[:1200] if paragraphs else None
        if meta_description and role in {"official_home", "official_about", "official_history", "founding_purpose"}:
            if not paragraph_summary or "product matches update" in paragraph_summary.lower():
                return meta_description[:600]
        if paragraph_summary:
            return paragraph_summary
        if meta_description:
            return meta_description[:600]
        if headings:
            return " ".join(headings[:3])[:400]
        if title:
            return f"{title} official page."
        return None

    def _extract_paragraphs(self, soup: BeautifulSoup) -> List[str]:
        blocked_fragments = (
            "find a store",
            "help",
            "sign in",
            "join us",
            "skip to main content",
            "cookie",
            "privacy policy",
            "terms of use",
        )
        paragraphs: List[str] = []
        seen = set()
        for node in soup.select("main p, article p, section p, p"):
            text = " ".join(node.get_text(" ", strip=True).split())
            if len(text) < 50:
                continue
            lowered = text.lower()
            if any(fragment in lowered for fragment in blocked_fragments):
                continue
            if lowered in seen:
                continue
            seen.add(lowered)
            paragraphs.append(text)
            if len(paragraphs) >= 8:
                break
        return paragraphs

    def _extract_timeline_candidates(
        self,
        url: str,
        headings: List[str],
        paragraphs: List[str],
    ) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        seen = set()
        for index, text in enumerate([*headings, *paragraphs]):
            years = self._find_years(text)
            if not years:
                continue
            year = years[0]
            if year < 1800 or year > datetime.now().year + 1:
                continue
            key = (year, text[:80].lower())
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                {
                    "year": year,
                    "title": text[:120],
                    "description": text[:500],
                    "event_type": self._classify_event_type(text, url),
                    "source_url": url,
                    "source_kind": "source_packet",
                    "sort_key": year * 100 + index,
                }
            )
        candidates.sort(key=lambda item: (item["year"], item["sort_key"], item["title"].lower()))
        return candidates

    def _build_history_timeline(
        self,
        v1_timeline: List[Dict[str, Any]],
        source_packets: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        if v1_timeline:
            normalized = []
            for item in v1_timeline:
                year = self._coerce_year(item.get("year"))
                normalized.append(
                    {
                        **item,
                        "year": year,
                        "sort_key": item.get("sort_key", year or 9999),
                    }
                )
            normalized.sort(key=lambda item: (item.get("year") is None, item.get("year") or 9999, item.get("title") or ""))
            for item in normalized:
                item.pop("sort_key", None)
            return normalized

        fallback_events: List[Dict[str, Any]] = []
        seen = set()
        for packet in source_packets:
            for candidate in packet.get("timeline_candidates", []):
                key = (candidate.get("year"), candidate.get("title"))
                if key in seen:
                    continue
                seen.add(key)
                fallback_events.append(dict(candidate))
        fallback_events.sort(key=lambda item: (item.get("year") is None, item.get("year") or 9999, item.get("title") or ""))
        for item in fallback_events:
            item.pop("sort_key", None)
        return fallback_events[:10]

    def _best_packet_summary(self, source_packets: List[Dict[str, Any]], preferred_roles: set[str]) -> Optional[str]:
        for packet in source_packets:
            if packet.get("role") in preferred_roles and packet.get("summary"):
                return packet["summary"]
        for packet in source_packets:
            if packet.get("summary"):
                return packet["summary"]
        return None

    def _build_review_packet(
        self,
        *,
        brand_item: BrandRegistryItem,
        entity: Dict[str, Any],
        brand_record: Optional[Dict[str, Any]],
        narrative: Dict[str, Any],
        selected_sources: List[SelectedSource],
        source_packets: List[Dict[str, Any]],
        history_timeline: List[Dict[str, Any]],
        status: str,
        layered_claims: Dict[str, List[Dict[str, Any]]],
        crawl_summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        missing_fields = self._collect_missing_fields(entity, selected_sources, narrative, history_timeline)
        review_flags = self._collect_review_flags(entity, selected_sources, source_packets, missing_fields, status)
        layer_payload = build_review_packet_from_layers(
            verified_claims=layered_claims.get("verified_claims", []),
            candidate_claims=layered_claims.get("candidate_claims", []),
            conflicts=layered_claims.get("conflicts", []),
            crawl_summary={
                "root_url": crawl_summary.get("root_url"),
                "retained_count": crawl_summary.get("retained_count", 0),
                "dropped_count": crawl_summary.get("dropped_count", 0),
                "backend": crawl_summary.get("backend"),
                "backend_notes": crawl_summary.get("backend_notes", []),
            },
        )
        packet = {
            "brand_id": brand_item.brand_id,
            "display_name": brand_item.display_name,
            "status": status,
            "matched_v1": bool(brand_record and brand_record.get("matched")),
            "selected_sources": [item.to_dict() for item in selected_sources],
            "source_packets": [
                {
                    "role": packet.get("role"),
                    "url": packet.get("url"),
                    "title": packet.get("title"),
                    "source_type": packet.get("source_type"),
                    "score": packet.get("score"),
                    "headings": packet.get("headings", [])[:5],
                    "summary": packet.get("summary"),
                    "timeline_candidates": packet.get("timeline_candidates", [])[:3],
                }
                for packet in source_packets
            ],
            "timeline_candidates": history_timeline[:10],
            "narrative_preview": {
                "origin_story_summary": narrative.get("origin_story_summary"),
                "founding_purpose_summary": narrative.get("founding_purpose_summary"),
                "mission_or_positioning_summary": narrative.get("mission_or_positioning_summary"),
            },
            "missing_fields": missing_fields,
            "review_flags": review_flags,
            "recommended_manual_actions": self._build_manual_actions(missing_fields, review_flags),
            "review": {
                "status": "needs_manual_review" if missing_fields or review_flags else "light_review",
                "confidence": 0.7 if status == "ok" else 0.45,
            },
        }
        packet.update(layer_payload)
        return packet

    def _collect_missing_fields(
        self,
        entity: Dict[str, Any],
        selected_sources: List[SelectedSource],
        narrative: Dict[str, Any],
        history_timeline: List[Dict[str, Any]],
    ) -> List[str]:
        roles = {item.role for item in selected_sources}
        missing: List[str] = []
        if not entity.get("official_websites"):
            missing.append("missing_official_website")
        if "wikipedia" not in roles:
            missing.append("missing_wikipedia_anchor")
        if "logo_history" not in roles:
            missing.append("missing_logo_history_source")
        if not narrative.get("origin_story_summary"):
            missing.append("missing_origin_story_summary")
        if not narrative.get("founding_purpose_summary"):
            missing.append("missing_founding_purpose_summary")
        if not history_timeline:
            missing.append("missing_history_timeline")
        return missing

    def _collect_review_flags(
        self,
        entity: Dict[str, Any],
        selected_sources: List[SelectedSource],
        source_packets: List[Dict[str, Any]],
        missing_fields: List[str],
        status: str,
    ) -> List[str]:
        flags: List[str] = []
        roles = {item.role for item in selected_sources}
        wikipedia_title = entity.get("wikipedia_title")
        if wikipedia_title and "wikipedia" in roles:
            normalized_title = wikipedia_title.replace("_", " ").lower()
            normalized_brand = entity.get("canonical_name", "").replace("_", " ").lower()
            if normalized_brand and normalized_brand not in normalized_title:
                flags.append("wikipedia_title_mismatch_possible")
        if status == "partial":
            flags.append("needs_manual_narrative_review")
        if not any(packet.get("role") in {"official_about", "official_history", "founding_purpose"} for packet in source_packets):
            flags.append("thin_official_context")
        if "missing_logo_history_source" in missing_fields:
            flags.append("logo_needs_manual_confirmation")
        return flags

    def _build_manual_actions(self, missing_fields: List[str], review_flags: List[str]) -> List[str]:
        actions: List[str] = []
        if "missing_logo_history_source" in missing_fields:
            actions.append("人工確認官方品牌指南、媒體包或新聞稿中的 logo 與沿革資訊。")
        if "missing_wikipedia_anchor" in missing_fields or "wikipedia_title_mismatch_possible" in review_flags:
            actions.append("人工確認 Wikipedia 是否存在正確品牌條目，避免抓到母公司或同名詞條。")
        if "thin_official_context" in review_flags:
            actions.append("人工查看 official/about/history 頁，補品牌創立初衷與定位描述。")
        if "missing_history_timeline" in missing_fields:
            actions.append("人工從官方歷史頁、收購新聞稿或品牌介紹頁補重要年份事件。")
        if not actions:
            actions.append("人工快速抽查 selected sources 與 narrative 是否符合品牌本體。")
        return actions

    @staticmethod
    def _find_years(text: str) -> List[int]:
        return [int(match) for match in re.findall(r"\b(18\d{2}|19\d{2}|20\d{2}|21\d{2})\b", text)]

    def _classify_event_type(self, text: str, url: str) -> str:
        lowered = f"{text} {url}".lower()
        if "logo" in lowered or "identity" in lowered or "branding" in lowered:
            return "logo_change"
        if "acquir" in lowered or "merger" in lowered:
            return "acquisition"
        if "found" in lowered or "launch" in lowered or "introduced" in lowered or "started" in lowered:
            return "brand_milestone"
        return "historical_note"

    @staticmethod
    def _coerce_year(value: Any) -> Optional[int]:
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            match = re.search(r"(18\d{2}|19\d{2}|20\d{2}|21\d{2})", value)
            if match:
                return int(match.group(1))
        return None

    @staticmethod
    def _classify_brand_type(description: Optional[str]) -> str:
        text = (description or "").lower()
        if "sub-brand" in text or "brand" in text:
            return "brand_family_member"
        if "company" in text or "corporation" in text:
            return "subsidiary_company"
        return "related_entity"

    @staticmethod
    def _brand_id_from_name(name: str) -> str:
        return "".join(ch.lower() if ch.isalnum() else "_" for ch in name).strip("_")

    @staticmethod
    def _netloc(url: str) -> str:
        return urlparse(url).netloc.lower()

    @staticmethod
    def _normalize_title_tokens(value: str) -> List[str]:
        cleaned = value.replace("_", " ").replace("(", " ").replace(")", " ").replace(",", " ")
        return [token.lower() for token in cleaned.split() if token.strip()]
