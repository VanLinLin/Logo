from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .models import CompanySeed, GraphClaim, GraphEdge, GraphEntity
from .storage import ensure_graph_layout, read_json_if_exists, slugify, write_json


OWNERSHIP_LIFECYCLE_OVERRIDES: Dict[str, Dict[str, Any]] = {
    "nike": {
        "entity_type": "parent_brand",
        "relationship_type": "is_core_brand_of",
        "status": "current",
        "start_year": 1964,
        "end_year": None,
        "confidence": 0.95,
        "notes": "Parent/core Nike brand. Blue Ribbon Sports was founded in 1964 and became Nike in 1971.",
    },
    "jordan_brand": {
        "entity_type": "owned_brand",
        "relationship_type": "owns_brand",
        "status": "current",
        "start_year": 1984,
        "end_year": None,
        "confidence": 0.9,
        "notes": "Nike-created Jordan brand line that grew from Michael Jordan's Nike partnership.",
    },
    "converse": {
        "entity_type": "owned_brand",
        "relationship_type": "owns_brand",
        "status": "current",
        "start_year": 2003,
        "end_year": None,
        "confidence": 0.9,
        "notes": "Nike acquired Converse in 2003; verify against current filings before final publication.",
    },
    "cole_haan": {
        "entity_type": "former_owned_brand",
        "relationship_type": "formerly_owned_brand",
        "status": "former",
        "start_year": 1988,
        "end_year": 2013,
        "confidence": 0.9,
        "notes": "Former Nike-owned brand; sale completed in fiscal 2013.",
    },
    "hurley_international": {
        "entity_type": "former_owned_brand",
        "relationship_type": "formerly_owned_brand",
        "status": "former",
        "start_year": 2002,
        "end_year": 2019,
        "confidence": 0.9,
        "notes": "Former Nike-owned surf brand; sold to Bluestar Alliance.",
    },
    "umbro": {
        "entity_type": "former_owned_brand",
        "relationship_type": "formerly_owned_brand",
        "status": "former",
        "start_year": 2008,
        "end_year": 2012,
        "confidence": 0.9,
        "notes": "Former Nike-owned football brand; sold to Iconix.",
    },
    "nike_vision": {
        "entity_type": "licensed_product_line",
        "relationship_type": "licenses_brand_line",
        "status": "licensed",
        "start_year": 1999,
        "end_year": None,
        "confidence": 0.78,
        "notes": "Nike eyewear line/license, not modeled as a standalone owned subsidiary.",
    },
    "rtfkt": {
        "entity_type": "acquired_brand",
        "relationship_type": "acquired_brand",
        "status": "uncertain_or_inactive",
        "start_year": 2021,
        "end_year": 2025,
        "confidence": 0.62,
        "notes": "Acquired in 2021; later inactive/sale status needs stricter verification.",
    },
}


SERIES_ALIASES: Dict[str, str] = {
    "nike skateboarding": "nike_sb",
    "nike sb": "nike_sb",
    "nike acg": "nike_acg",
    "nike golf": "nike_golf",
    "nike pro": "nike_pro",
    "nike+": "nike_plus",
    "nike plus": "nike_plus",
    "nike blazers": "nike_blazer",
    "nike blazer": "nike_blazer",
    "air force 1": "air_force_1",
    "nike dunk": "nike_dunk",
    "air max": "air_max",
    "foamposite": "foamposite",
    "nike cr7": "nike_cr7",
    "nike mercurial": "nike_mercurial",
    "nike free": "nike_free",
    "nike react": "nike_react",
    "nike pegasus": "nike_pegasus",
    "air jordan": "air_jordan",
}


SERIES_BOOTSTRAP: Dict[str, Dict[str, Any]] = {
    "nike_sb": {
        "display_name": "Nike SB",
        "entity_type": "sub_brand",
        "parent_id": "nike",
        "relationship_type": "has_sub_brand",
        "start_year": 2002,
    },
    "nike_acg": {
        "display_name": "Nike ACG",
        "entity_type": "sub_brand",
        "parent_id": "nike",
        "relationship_type": "has_sub_brand",
        "start_year": 1989,
    },
    "nike_golf": {
        "display_name": "Nike Golf",
        "entity_type": "product_line",
        "parent_id": "nike",
        "relationship_type": "has_product_line",
    },
    "nike_pro": {
        "display_name": "Nike Pro",
        "entity_type": "product_line",
        "parent_id": "nike",
        "relationship_type": "has_product_line",
    },
    "nike_plus": {
        "display_name": "Nike+",
        "entity_type": "digital_product_line",
        "parent_id": "nike",
        "relationship_type": "has_product_line",
        "start_year": 2006,
    },
    "nike_blazer": {
        "display_name": "Nike Blazer",
        "entity_type": "model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 1973,
    },
    "air_force_1": {
        "display_name": "Air Force 1",
        "entity_type": "model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 1982,
    },
    "nike_dunk": {
        "display_name": "Nike Dunk",
        "entity_type": "model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 1985,
    },
    "air_max": {
        "display_name": "Air Max",
        "entity_type": "product_franchise",
        "parent_id": "nike",
        "relationship_type": "has_product_line",
        "start_year": 1987,
    },
    "foamposite": {
        "display_name": "Foamposite",
        "entity_type": "technology_or_model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 1997,
    },
    "nike_cr7": {
        "display_name": "Nike CR7",
        "entity_type": "athlete_product_line",
        "parent_id": "nike",
        "relationship_type": "has_product_line",
    },
    "nike_mercurial": {
        "display_name": "Nike Mercurial",
        "entity_type": "model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 1998,
    },
    "nike_free": {
        "display_name": "Nike Free",
        "entity_type": "technology_or_model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 2004,
    },
    "nike_react": {
        "display_name": "Nike React",
        "entity_type": "technology_or_model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 2017,
    },
    "nike_pegasus": {
        "display_name": "Nike Pegasus",
        "entity_type": "model_family",
        "parent_id": "nike",
        "relationship_type": "has_model_family",
        "start_year": 1983,
    },
    "air_jordan": {
        "display_name": "Air Jordan",
        "entity_type": "product_franchise",
        "parent_id": "jordan_brand",
        "relationship_type": "has_product_line",
        "start_year": 1984,
    },
}


SERIES_PATTERN = re.compile(
    r"\b("
    r"Nike Skateboarding|Nike SB|Nike ACG|Nike Golf|Nike Pro|Nike\+|Nike Plus|"
    r"Nike Blazers?|Air Force 1|Nike Dunk|Air Max|Foamposite|Nike CR7|"
    r"Nike Mercurial|Nike Free|Nike React|Nike Pegasus|Air Jordan"
    r")\b",
    re.IGNORECASE,
)


class BrandGraphBuilder:
    """
    Build the v3 entity graph from the v2 company baseline plus series-level
    candidates. LLM/search should eventually feed this layer, but this builder
    keeps verified and candidate layers explicit instead of treating discovery as truth.
    """

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root
        self.company_data_root = repo_root / "data" / "companies"
        self.graph_data_root = repo_root / "data" / "graphs"

    def build_from_company_workspace(self, seed: CompanySeed) -> Dict[str, Any]:
        company_root = self.company_data_root / slugify(seed.company_id)
        graph_layout = ensure_graph_layout(self.graph_data_root, seed.company_id)
        company_knowledge = read_json_if_exists(company_root / "company_knowledge.json", {})
        company_payload = read_json_if_exists(company_root / "company.json", {})
        registry = read_json_if_exists(company_root / "brand_registry.json", [])
        relationships = read_json_if_exists(company_root / "relationships.json", [])

        entities: Dict[str, GraphEntity] = {}
        edges: Dict[str, GraphEdge] = {}
        claims: Dict[str, GraphClaim] = {}

        company_entity = self._company_entity(seed, company_payload)
        entities[company_entity.entity_id] = company_entity

        for brand_summary in company_knowledge.get("brands", []):
            brand_id = brand_summary.get("brand_id")
            if not brand_id:
                continue
            brand_root = company_root / "brands" / slugify(brand_id)
            profile = read_json_if_exists(brand_root / "brand_profile.json", {})
            narrative = read_json_if_exists(brand_root / "brand_narrative.json", {})
            logo_asset = read_json_if_exists(brand_root / "logo_asset.json", {})
            registry_item = next((item for item in registry if item.get("brand_id") == brand_id), {})
            relationship = next((item for item in relationships if item.get("target_entity_id") == brand_id), {})
            entity, edge = self._brand_entity_and_edge(
                seed=seed,
                brand_summary=brand_summary,
                profile=profile,
                registry_item=registry_item,
                relationship=relationship,
                logo_asset=logo_asset,
            )
            entities[entity.entity_id] = entity
            edges[edge.edge_id] = edge
            self._add_claim(
                claims,
                entity.entity_id,
                "origin_story_summary",
                narrative.get("origin_story_summary"),
                self._first_source_url(brand_summary, profile),
                status="candidate" if entity.status not in {"current", "former"} else "verified",
                confidence=entity.confidence,
            )

            series_hits = self._extract_series_candidates(brand_id, narrative, profile)
            for series_id, evidence in series_hits.items():
                self._upsert_series_node(seed, entities, edges, claims, series_id, evidence)

        for series_name in seed.priority_series:
            series_id = normalize_series_id(series_name)
            self._upsert_series_node(
                seed,
                entities,
                edges,
                claims,
                series_id,
                {
                    "source_url": None,
                    "evidence_text": f"Priority series provided by seed input: {series_name}",
                    "status": "seeded",
                    "confidence": 0.72,
                },
            )

        summary = self._summary(seed, entities.values(), edges.values(), claims.values())
        write_json(graph_layout["graph_root"] / "graph_entities.json", [item.to_dict() for item in entities.values()])
        write_json(graph_layout["graph_root"] / "graph_edges.json", [item.to_dict() for item in edges.values()])
        write_json(graph_layout["graph_root"] / "graph_claims.json", [item.to_dict() for item in claims.values()])
        write_json(graph_layout["graph_root"] / "graph_summary.json", summary)
        return summary

    def _company_entity(self, seed: CompanySeed, company_payload: Dict[str, Any]) -> GraphEntity:
        entity_payload = company_payload.get("company_entity", {})
        return GraphEntity(
            entity_id=seed.company_id,
            display_name=seed.company_name,
            canonical_name=entity_payload.get("canonical_name") or seed.company_name,
            entity_type="company",
            status="current",
            ultimate_parent_id=seed.company_id,
            wikidata_id=seed.wikidata_id,
            wikipedia_title=seed.wikipedia_title,
            official_websites=seed.official_websites,
            confidence=0.95,
            evidence_refs=[f"https://www.wikidata.org/wiki/{seed.wikidata_id}"] if seed.wikidata_id else [],
            notes=seed.notes,
        )

    def _brand_entity_and_edge(
        self,
        *,
        seed: CompanySeed,
        brand_summary: Dict[str, Any],
        profile: Dict[str, Any],
        registry_item: Dict[str, Any],
        relationship: Dict[str, Any],
        logo_asset: Dict[str, Any],
    ) -> Tuple[GraphEntity, GraphEdge]:
        brand_id = brand_summary["brand_id"]
        override = OWNERSHIP_LIFECYCLE_OVERRIDES.get(brand_id, {})
        entity_type = override.get("entity_type") or registry_item.get("brand_type") or "owned_brand"
        status = override.get("status") or ("current" if relationship.get("relationship_type") == "owns_brand" else "candidate")
        display_name = brand_summary.get("display_name") or profile.get("display_name") or registry_item.get("display_name") or brand_id
        evidence_refs = []
        if profile.get("wikidata_id"):
            evidence_refs.append(f"https://www.wikidata.org/wiki/{profile['wikidata_id']}")
        if brand_summary.get("wikipedia_title"):
            evidence_refs.append(f"https://en.wikipedia.org/wiki/{str(brand_summary['wikipedia_title']).replace(' ', '_')}")
        if brand_summary.get("logo_history_url"):
            evidence_refs.append(brand_summary["logo_history_url"])
        entity = GraphEntity(
            entity_id=brand_id,
            display_name=display_name,
            canonical_name=profile.get("canonical_name") or registry_item.get("canonical_name") or display_name,
            entity_type=entity_type,
            status=status,
            ultimate_parent_id=seed.company_id,
            wikidata_id=profile.get("wikidata_id") or brand_summary.get("wikidata_id"),
            wikipedia_title=profile.get("wikipedia_title") or brand_summary.get("wikipedia_title"),
            official_websites=profile.get("official_websites", []),
            logo_asset=logo_asset,
            start_year=override.get("start_year"),
            end_year=override.get("end_year"),
            confidence=override.get("confidence", 0.7),
            evidence_refs=evidence_refs,
            notes=override.get("notes") or registry_item.get("discovery_notes"),
        )
        relationship_type = override.get("relationship_type") or relationship.get("relationship_type") or "related_to"
        edge = GraphEdge(
            edge_id=f"{seed.company_id}__{relationship_type}__{brand_id}",
            source_entity_id=seed.company_id,
            target_entity_id=brand_id,
            relationship_type=relationship_type,
            status=status,
            confidence=entity.confidence,
            start_year=entity.start_year,
            end_year=entity.end_year,
            evidence_refs=evidence_refs,
            notes=entity.notes,
        )
        return entity, edge

    def _extract_series_candidates(
        self,
        brand_id: str,
        narrative: Dict[str, Any],
        profile: Dict[str, Any],
    ) -> Dict[str, Dict[str, Any]]:
        texts: List[Tuple[str, Optional[str]]] = []
        for field in ("origin_story_summary", "founding_purpose_summary", "mission_or_positioning_summary"):
            if narrative.get(field):
                texts.append((str(narrative[field]), self._source_url_from_narrative(narrative)))
        for event in narrative.get("history_timeline", []) or []:
            blob = " ".join(str(event.get(key) or "") for key in ("title", "description", "event_type"))
            texts.append((blob, event.get("source_url") or event.get("evidence_locator")))
        if profile.get("description"):
            texts.append((str(profile["description"]), None))

        hits: Dict[str, Dict[str, Any]] = {}
        for text, source_url in texts:
            for match in SERIES_PATTERN.finditer(text):
                raw = match.group(1)
                series_id = normalize_series_id(raw)
                if series_id not in SERIES_BOOTSTRAP:
                    continue
                existing = hits.get(series_id)
                evidence_text = shrink_text(text, raw)
                if existing is None or len(evidence_text) > len(existing.get("evidence_text", "")):
                    hits[series_id] = {
                        "source_url": source_url,
                        "evidence_text": evidence_text,
                        "source_brand_id": brand_id,
                        "status": "candidate",
                        "confidence": 0.58,
                    }
        return hits

    def _upsert_series_node(
        self,
        seed: CompanySeed,
        entities: Dict[str, GraphEntity],
        edges: Dict[str, GraphEdge],
        claims: Dict[str, GraphClaim],
        series_id: str,
        evidence: Dict[str, Any],
    ) -> None:
        spec = SERIES_BOOTSTRAP.get(series_id)
        if spec is None:
            display_name = evidence.get("display_name") or series_id.replace("_", " ").title()
            spec = {
                "display_name": display_name,
                "entity_type": "product_line",
                "parent_id": "nike" if "nike" in series_id else seed.company_id,
                "relationship_type": "has_product_line",
            }
        parent_id = spec.get("parent_id") or seed.company_id
        status = evidence.get("status", "candidate")
        confidence = max(float(evidence.get("confidence", 0.5)), 0.68 if status == "seeded" else 0.0)
        evidence_refs = [evidence["source_url"]] if evidence.get("source_url") else []
        if series_id not in entities:
            entities[series_id] = GraphEntity(
                entity_id=series_id,
                display_name=spec["display_name"],
                canonical_name=spec["display_name"],
                entity_type=spec["entity_type"],
                status=status,
                ultimate_parent_id=seed.company_id,
                start_year=spec.get("start_year"),
                end_year=spec.get("end_year"),
                confidence=confidence,
                evidence_refs=evidence_refs,
                notes="Series-level candidate in v3 graph. Needs official-source verification before promotion.",
            )
        else:
            entity = entities[series_id]
            entity.confidence = max(entity.confidence, confidence)
            entity.evidence_refs = sorted(set(entity.evidence_refs + evidence_refs))
            if status == "seeded":
                entity.status = "seeded"

        relationship_type = spec.get("relationship_type", "has_product_line")
        edge_id = f"{parent_id}__{relationship_type}__{series_id}"
        edges[edge_id] = GraphEdge(
            edge_id=edge_id,
            source_entity_id=parent_id,
            target_entity_id=series_id,
            relationship_type=relationship_type,
            status=status,
            confidence=confidence,
            start_year=spec.get("start_year"),
            end_year=spec.get("end_year"),
            evidence_refs=evidence_refs,
            notes=f"Candidate edge discovered from {evidence.get('source_brand_id') or 'seed'} context.",
        )
        self._add_claim(
            claims,
            series_id,
            "graph_membership",
            {
                "parent_id": parent_id,
                "relationship_type": relationship_type,
                "entity_type": spec["entity_type"],
            },
            evidence.get("source_url"),
            status=status,
            confidence=confidence,
            evidence_text=evidence.get("evidence_text"),
        )

    def _add_claim(
        self,
        claims: Dict[str, GraphClaim],
        entity_id: str,
        field_name: str,
        value: Any,
        source_url: Optional[str],
        *,
        status: str,
        confidence: float,
        evidence_text: Optional[str] = None,
    ) -> None:
        if value in (None, "", [], {}):
            return
        claim_id = slugify(f"{entity_id}__{field_name}__{source_url or 'seed'}")
        claims[claim_id] = GraphClaim(
            claim_id=claim_id,
            entity_id=entity_id,
            field_name=field_name,
            value=value,
            source_url=source_url,
            status=status,
            confidence=confidence,
            evidence_text=evidence_text or (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)),
        )

    def _summary(
        self,
        seed: CompanySeed,
        entities: Iterable[GraphEntity],
        edges: Iterable[GraphEdge],
        claims: Iterable[GraphClaim],
    ) -> Dict[str, Any]:
        entity_list = [item.to_dict() for item in entities]
        edge_list = [item.to_dict() for item in edges]
        claim_list = [item.to_dict() for item in claims]
        lookup = {}
        for entity in entity_list:
            names = {entity["entity_id"], entity["display_name"], entity.get("canonical_name") or ""}
            for name in names:
                normalized = slugify(str(name))
                if normalized:
                    lookup[normalized] = entity["entity_id"]
        return {
            "schema_version": "logo_schema_v3_brand_graph",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "graph_id": seed.company_id,
            "root_entity_id": seed.company_id,
            "entity_count": len(entity_list),
            "edge_count": len(edge_list),
            "claim_count": len(claim_list),
            "entity_type_counts": count_by(entity_list, "entity_type"),
            "status_counts": count_by(entity_list, "status"),
            "relationship_type_counts": count_by(edge_list, "relationship_type"),
            "lookup_by_name": lookup,
            "entities": entity_list,
            "edges": edge_list,
            "claims": claim_list,
        }

    def _first_source_url(self, brand_summary: Dict[str, Any], profile: Dict[str, Any]) -> Optional[str]:
        for source in brand_summary.get("selected_sources", []) or profile.get("selected_primary_sources", []):
            if source.get("url"):
                return source["url"]
        return None

    def _source_url_from_narrative(self, narrative: Dict[str, Any]) -> Optional[str]:
        for source in narrative.get("narrative_sources", []) or []:
            if isinstance(source, dict) and source.get("url"):
                return source["url"]
            if isinstance(source, str) and source.startswith("http"):
                return source
        return None


def normalize_series_id(name: str) -> str:
    normalized = re.sub(r"\s+", " ", name.strip().lower().replace("_", " "))
    return SERIES_ALIASES.get(normalized, slugify(normalized))


def shrink_text(text: str, needle: str, *, window: int = 240) -> str:
    clean = " ".join(str(text).split())
    index = clean.lower().find(needle.lower())
    if index < 0:
        return clean[: window * 2]
    start = max(0, index - window)
    end = min(len(clean), index + len(needle) + window)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end]}{suffix}"


def count_by(items: List[Dict[str, Any]], field_name: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for item in items:
        key = str(item.get(field_name) or "unknown")
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))
