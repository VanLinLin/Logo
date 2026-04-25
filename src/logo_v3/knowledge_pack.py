from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .models import CompanySeed
from .storage import ensure_graph_layout, read_json_if_exists, slugify, write_json


BRAND_NARRATIVE_FIELDS = (
    "origin_story_summary",
    "founding_purpose_summary",
    "mission_or_positioning_summary",
)


class KnowledgePackBuilder:
    """
    Build a query-facing knowledge pack that links graph entities, relationships,
    historical narratives, timeline events, logos, claims, and source evidence.

    The graph answers "what is connected to what"; this pack answers
    "what do we know about each node, why, and from which evidence".
    """

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root
        self.company_root = repo_root / "data" / "companies"
        self.graph_root = repo_root / "data" / "graphs"

    def build(self, seed: CompanySeed) -> Dict[str, Any]:
        graph_layout = ensure_graph_layout(self.graph_root, seed.company_id)
        graph_root = graph_layout["graph_root"]
        company_root = self.company_root / slugify(seed.company_id)
        summary = read_json_if_exists(graph_root / "graph_summary.json", {})
        entities = summary.get("entities") or read_json_if_exists(graph_root / "graph_entities.json", [])
        edges = summary.get("edges") or read_json_if_exists(graph_root / "graph_edges.json", [])
        claims = summary.get("claims") or read_json_if_exists(graph_root / "graph_claims.json", [])

        edge_lookup = relationship_indexes(edges)
        claim_lookup = claims_by_entity(claims)
        entity_lookup = {item["entity_id"]: item for item in entities}
        knowledge_entries: List[Dict[str, Any]] = []
        global_timeline: List[Dict[str, Any]] = []

        for entity in entities:
            entry = self._entity_knowledge(
                seed=seed,
                entity=entity,
                entity_lookup=entity_lookup,
                company_root=company_root,
                graph_root=graph_root,
                incoming_edges=edge_lookup["incoming"].get(entity["entity_id"], []),
                outgoing_edges=edge_lookup["outgoing"].get(entity["entity_id"], []),
                claims=claim_lookup.get(entity["entity_id"], []),
            )
            knowledge_entries.append(entry)
            global_timeline.extend(entry["timeline"])
            entity_dir = graph_root / "entities" / slugify(entity["entity_id"])
            write_json(entity_dir / "knowledge.json", entry)

        global_timeline.extend(relationship_events(edges, entity_lookup))
        global_timeline = sorted(
            dedupe_events(global_timeline),
            key=lambda item: (
                999999 if item.get("year") is None else int(item["year"]),
                item.get("entity_id") or "",
                item.get("event_type") or "",
                item.get("title") or "",
            ),
        )
        pack = {
            "schema_version": "logo_schema_v3_knowledge_pack",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "graph_id": seed.company_id,
            "root_entity_id": seed.company_id,
            "entity_count": len(knowledge_entries),
            "relationship_count": len(edges),
            "claim_count": len(claims),
            "knowledge_completeness": completeness_summary(knowledge_entries),
            "query_index": build_query_index(knowledge_entries, global_timeline),
            "entities": knowledge_entries,
            "relationships": edges,
            "claims": claims,
            "global_timeline": global_timeline,
        }
        write_json(graph_root / "knowledge_base.json", pack)
        return pack

    def _entity_knowledge(
        self,
        *,
        seed: CompanySeed,
        entity: Dict[str, Any],
        entity_lookup: Dict[str, Dict[str, Any]],
        company_root: Path,
        graph_root: Path,
        incoming_edges: List[Dict[str, Any]],
        outgoing_edges: List[Dict[str, Any]],
        claims: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        brand_narrative = self._load_brand_narrative(seed, entity, company_root)
        series_evidence = self._load_series_evidence(entity, graph_root)
        narrative = merge_narrative(entity, brand_narrative, series_evidence, claims)
        timeline = build_entity_timeline(entity, brand_narrative, series_evidence, incoming_edges, outgoing_edges)
        source_evidence = build_source_evidence(entity, brand_narrative, series_evidence, claims)
        parent_ids = [edge.get("source_entity_id") for edge in incoming_edges if edge.get("source_entity_id")]
        child_ids = [edge.get("target_entity_id") for edge in outgoing_edges if edge.get("target_entity_id")]
        related_ids = sorted(set(parent_ids + child_ids))
        return {
            "entity_id": entity["entity_id"],
            "display_name": entity.get("display_name"),
            "canonical_name": entity.get("canonical_name"),
            "entity_type": entity.get("entity_type"),
            "status": entity.get("status"),
            "confidence": entity.get("confidence"),
            "lifecycle": {
                "start_year": entity.get("start_year"),
                "end_year": entity.get("end_year"),
                "is_current": entity.get("end_year") is None and entity.get("status") not in {"former", "uncertain_or_inactive"},
            },
            "logo_asset": entity.get("logo_asset") or {},
            "narrative": narrative,
            "timeline": timeline,
            "relationships": {
                "parents": decorate_related_entities(parent_ids, entity_lookup),
                "children": decorate_related_entities(child_ids, entity_lookup),
                "incoming_edges": incoming_edges,
                "outgoing_edges": outgoing_edges,
                "related_entity_ids": related_ids,
            },
            "claims": claims,
            "source_evidence": source_evidence,
            "retrieval_artifacts": series_evidence.get("retrieval_artifacts", {}),
            "quality": {
                "has_narrative": bool(narrative.get("origin_story_summary") or narrative.get("history_context_summary")),
                "has_timeline": bool(timeline),
                "has_logo": bool((entity.get("logo_asset") or {}).get("url")),
                "support_level": series_evidence.get("verification_report", {}).get("support_level"),
                "verified": series_evidence.get("verification_report", {}).get("verified", entity.get("status") in {"current", "former"}),
            },
        }

    def _load_brand_narrative(self, seed: CompanySeed, entity: Dict[str, Any], company_root: Path) -> Dict[str, Any]:
        candidate_ids = [entity["entity_id"]]
        if entity["entity_id"] == seed.company_id:
            candidate_ids.extend(["nike", slugify(seed.company_name)])
        for candidate_id in candidate_ids:
            path = company_root / "brands" / slugify(candidate_id) / "brand_narrative.json"
            if path.exists():
                return read_json_if_exists(path, {})
        return {}

    def _load_series_evidence(self, entity: Dict[str, Any], graph_root: Path) -> Dict[str, Any]:
        entity_dir = graph_root / "entities" / slugify(entity["entity_id"])
        selected_sources = read_json_if_exists(entity_dir / "selected_sources.json", [])
        source_packets = read_json_if_exists(entity_dir / "source_packets.json", [])
        verification_report = read_json_if_exists(entity_dir / "verification_report.json", {})
        return {
            "selected_sources": selected_sources,
            "source_packets": source_packets,
            "verification_report": verification_report,
            "retrieval_artifacts": {
                "url_candidates": str(entity_dir / "url_candidates.json") if (entity_dir / "url_candidates.json").exists() else None,
                "selected_sources": str(entity_dir / "selected_sources.json") if (entity_dir / "selected_sources.json").exists() else None,
                "source_packets": str(entity_dir / "source_packets.json") if (entity_dir / "source_packets.json").exists() else None,
                "verification_report": str(entity_dir / "verification_report.json") if (entity_dir / "verification_report.json").exists() else None,
            },
        }


def merge_narrative(
    entity: Dict[str, Any],
    brand_narrative: Dict[str, Any],
    series_evidence: Dict[str, Any],
    claims: List[Dict[str, Any]],
) -> Dict[str, Any]:
    narrative = {field: brand_narrative.get(field) for field in BRAND_NARRATIVE_FIELDS}
    narrative["key_milestones"] = brand_narrative.get("key_milestones", [])
    narrative["narrative_sources"] = brand_narrative.get("narrative_sources", [])
    if not any(narrative.get(field) for field in BRAND_NARRATIVE_FIELDS):
        summary = summarize_from_packets(entity, series_evidence.get("source_packets", []))
        narrative["origin_story_summary"] = summary
        narrative["history_context_summary"] = summary
        narrative["narrative_sources"] = source_refs_from_series(series_evidence)
    graph_membership_claims = [claim for claim in claims if claim.get("field_name") in {"graph_membership", "verified_parent_relationship"}]
    if graph_membership_claims:
        narrative["graph_context"] = [
            {
                "claim_id": claim.get("claim_id"),
                "value": claim.get("value"),
                "status": claim.get("status"),
                "confidence": claim.get("confidence"),
                "source_url": claim.get("source_url"),
            }
            for claim in graph_membership_claims
        ]
    return {key: value for key, value in narrative.items() if value not in (None, "", [], {})}


def summarize_from_packets(entity: Dict[str, Any], packets: List[Dict[str, Any]]) -> Optional[str]:
    name = str(entity.get("display_name") or entity["entity_id"])
    best_text = ""
    for packet in packets:
        if packet.get("fetch_status") != "ok":
            continue
        text = " ".join(str(packet.get(key) or "") for key in ("title", "description", "text"))
        if name_tokens_supported(name, text):
            best_text = text
            break
        if not best_text:
            best_text = text
    if not best_text:
        return None
    sentences = split_sentences(best_text)
    matched = [sentence for sentence in sentences if name_tokens_supported(name, sentence)]
    selected = matched[:3] if matched else sentences[:2]
    return " ".join(selected)[:900] if selected else None


def build_entity_timeline(
    entity: Dict[str, Any],
    brand_narrative: Dict[str, Any],
    series_evidence: Dict[str, Any],
    incoming_edges: List[Dict[str, Any]],
    outgoing_edges: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    if entity.get("start_year"):
        events.append(
            {
                "event_id": f"{entity['entity_id']}__start__{entity['start_year']}",
                "entity_id": entity["entity_id"],
                "year": entity.get("start_year"),
                "event_type": "entity_start",
                "title": f"{entity.get('display_name')} starts / enters graph",
                "description": entity.get("notes") or f"Start year recorded for {entity.get('display_name')}.",
                "source_refs": entity.get("evidence_refs", []),
            }
        )
    if entity.get("end_year"):
        events.append(
            {
                "event_id": f"{entity['entity_id']}__end__{entity['end_year']}",
                "entity_id": entity["entity_id"],
                "year": entity.get("end_year"),
                "event_type": "entity_end",
                "title": f"{entity.get('display_name')} leaves current lifecycle",
                "description": entity.get("notes") or f"End year recorded for {entity.get('display_name')}.",
                "source_refs": entity.get("evidence_refs", []),
            }
        )
    for item in brand_narrative.get("history_timeline", []) or []:
        event = dict(item)
        event.setdefault("entity_id", entity["entity_id"])
        event.setdefault("event_id", slugify(f"{entity['entity_id']}__{event.get('title')}__{event.get('year')}"))
        events.append(event)
    events.extend(extract_year_events_from_packets(entity, series_evidence.get("source_packets", [])))
    for edge in incoming_edges + outgoing_edges:
        if edge.get("start_year"):
            events.append(edge_event(edge, entity, "relationship_start", edge.get("start_year")))
        if edge.get("end_year"):
            events.append(edge_event(edge, entity, "relationship_end", edge.get("end_year")))
    return sorted(
        dedupe_events(events),
        key=lambda item: (999999 if item.get("year") is None else int(item["year"]), item.get("title") or ""),
    )


def extract_year_events_from_packets(entity: Dict[str, Any], packets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    name = str(entity.get("display_name") or entity["entity_id"])
    events = []
    for packet in packets:
        if packet.get("fetch_status") != "ok":
            continue
        text = " ".join(str(packet.get(key) or "") for key in ("title", "description", "text"))
        for sentence in split_sentences(text):
            if not name_tokens_supported(name, sentence):
                continue
            for year in re.findall(r"\b(19\d{2}|20\d{2})\b", sentence):
                events.append(
                    {
                        "event_id": slugify(f"{entity['entity_id']}__source_year__{year}__{sentence[:60]}"),
                        "entity_id": entity["entity_id"],
                        "year": int(year),
                        "event_type": "source_mentioned_year",
                        "title": f"{name} source mention: {year}",
                        "description": sentence[:600],
                        "source_refs": [packet.get("url")] if packet.get("url") else [],
                    }
                )
    return events[:8]


def edge_event(edge: Dict[str, Any], entity: Dict[str, Any], event_type: str, year: int) -> Dict[str, Any]:
    verb = "starts" if event_type == "relationship_start" else "ends"
    other_id = edge.get("source_entity_id") if edge.get("target_entity_id") == entity["entity_id"] else edge.get("target_entity_id")
    return {
        "event_id": f"{edge.get('edge_id')}__{event_type}__{year}",
        "entity_id": entity["entity_id"],
        "year": year,
        "event_type": event_type,
        "title": f"{edge.get('relationship_type')} {verb}",
        "description": f"Relationship {edge.get('relationship_type')} between {edge.get('source_entity_id')} and {edge.get('target_entity_id')} {verb} in {year}.",
        "related_entity_id": other_id,
        "source_refs": edge.get("evidence_refs", []),
    }


def relationship_events(edges: List[Dict[str, Any]], entity_lookup: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    events = []
    for edge in edges:
        source = entity_lookup.get(edge.get("source_entity_id"), {})
        target = entity_lookup.get(edge.get("target_entity_id"), {})
        if edge.get("start_year"):
            events.append(
                {
                    "event_id": f"{edge.get('edge_id')}__global_start__{edge.get('start_year')}",
                    "entity_id": target.get("entity_id"),
                    "year": edge.get("start_year"),
                    "event_type": "relationship_start",
                    "title": f"{source.get('display_name')} {edge.get('relationship_type')} {target.get('display_name')}",
                    "description": edge.get("notes") or "",
                    "source_entity_id": edge.get("source_entity_id"),
                    "target_entity_id": edge.get("target_entity_id"),
                    "source_refs": edge.get("evidence_refs", []),
                }
            )
        if edge.get("end_year"):
            events.append(
                {
                    "event_id": f"{edge.get('edge_id')}__global_end__{edge.get('end_year')}",
                    "entity_id": target.get("entity_id"),
                    "year": edge.get("end_year"),
                    "event_type": "relationship_end",
                    "title": f"{target.get('display_name')} relationship ends",
                    "description": edge.get("notes") or "",
                    "source_entity_id": edge.get("source_entity_id"),
                    "target_entity_id": edge.get("target_entity_id"),
                    "source_refs": edge.get("evidence_refs", []),
                }
            )
    return events


def build_source_evidence(
    entity: Dict[str, Any],
    brand_narrative: Dict[str, Any],
    series_evidence: Dict[str, Any],
    claims: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    evidence = []
    for source in brand_narrative.get("narrative_sources", []) or []:
        url = source.get("url") if isinstance(source, dict) else source
        if url:
            evidence.append({"url": url, "role": "brand_narrative", "source_type": source.get("source_type") if isinstance(source, dict) else None})
    for source in series_evidence.get("selected_sources", []):
        evidence.append(
            {
                "url": source.get("url"),
                "role": source.get("role"),
                "source_type": source.get("source_type"),
                "trust_policy": source.get("trust_policy"),
                "selection_reason": source.get("selection_reason"),
            }
        )
    for claim in claims:
        if claim.get("source_url"):
            evidence.append({"url": claim.get("source_url"), "role": f"claim:{claim.get('field_name')}", "status": claim.get("status")})
    for url in entity.get("evidence_refs", []) or []:
        evidence.append({"url": url, "role": "graph_entity_ref"})
    return dedupe_sources(evidence)


def source_refs_from_series(series_evidence: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        {"url": source.get("url"), "role": source.get("role"), "source_type": source.get("source_type")}
        for source in series_evidence.get("selected_sources", [])
        if source.get("url")
    ]


def relationship_indexes(edges: List[Dict[str, Any]]) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    incoming: Dict[str, List[Dict[str, Any]]] = {}
    outgoing: Dict[str, List[Dict[str, Any]]] = {}
    for edge in edges:
        incoming.setdefault(edge.get("target_entity_id"), []).append(edge)
        outgoing.setdefault(edge.get("source_entity_id"), []).append(edge)
    return {"incoming": incoming, "outgoing": outgoing}


def claims_by_entity(claims: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    output: Dict[str, List[Dict[str, Any]]] = {}
    for claim in claims:
        output.setdefault(claim.get("entity_id"), []).append(claim)
    return output


def decorate_related_entities(entity_ids: Iterable[str], entity_lookup: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    output = []
    for entity_id in entity_ids:
        entity = entity_lookup.get(entity_id)
        if not entity:
            continue
        output.append(
            {
                "entity_id": entity_id,
                "display_name": entity.get("display_name"),
                "entity_type": entity.get("entity_type"),
                "status": entity.get("status"),
            }
        )
    return output


def build_query_index(entries: List[Dict[str, Any]], timeline: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_name = {}
    by_type: Dict[str, List[str]] = {}
    by_year: Dict[str, List[str]] = {}
    for entry in entries:
        names = {entry["entity_id"], entry.get("display_name") or "", entry.get("canonical_name") or ""}
        for name in names:
            normalized = slugify(str(name))
            if normalized:
                by_name[normalized] = entry["entity_id"]
        by_type.setdefault(str(entry.get("entity_type")), []).append(entry["entity_id"])
    for event in timeline:
        if event.get("year") is not None and event.get("entity_id"):
            by_year.setdefault(str(event["year"]), []).append(event["entity_id"])
    return {
        "by_name": by_name,
        "by_type": {key: sorted(set(value)) for key, value in by_type.items()},
        "by_year": {key: sorted(set(value)) for key, value in by_year.items()},
    }


def completeness_summary(entries: List[Dict[str, Any]]) -> Dict[str, int]:
    return {
        "with_narrative": sum(1 for item in entries if item["quality"]["has_narrative"]),
        "with_timeline": sum(1 for item in entries if item["quality"]["has_timeline"]),
        "with_logo": sum(1 for item in entries if item["quality"]["has_logo"]),
        "verified": sum(1 for item in entries if item["quality"]["verified"]),
    }


def dedupe_sources(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    output = []
    for item in items:
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        output.append(item)
    return output


def dedupe_events(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    output = []
    for event in events:
        key = event.get("event_id") or (event.get("entity_id"), event.get("year"), event.get("title"))
        if key in seen:
            continue
        seen.add(key)
        output.append(event)
    return output


def split_sentences(text: str) -> List[str]:
    clean = " ".join(str(text).split())
    return [item.strip() for item in re.split(r"(?<=[.!?])\s+", clean) if len(item.strip()) >= 40]


def name_tokens_supported(name: str, text: str) -> bool:
    tokens = [token for token in re.split(r"[^a-z0-9]+", name.lower()) if token and token != "nike"]
    if not tokens:
        return False
    blob = text.lower()
    return all(token in blob for token in tokens)
