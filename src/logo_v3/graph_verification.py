from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, quote_plus

import requests
from bs4 import BeautifulSoup

from .models import CompanySeed, GraphClaim, SelectedSource, UrlCandidate
from .ranking import score_candidates, select_sources
from .retrieval import classify_source_type, netloc, search_duckduckgo, search_wikipedia, trust_policy_for_source_type
from .storage import ensure_graph_layout, read_json_if_exists, slugify, write_json


SERIES_ENTITY_TYPES = {
    "sub_brand",
    "product_line",
    "product_franchise",
    "model_family",
    "technology_or_model_family",
    "athlete_product_line",
    "digital_product_line",
}


class GraphVerifier:
    """
    Verify v3 graph candidate/seeded series nodes against retrievable sources.

    This pass is intentionally separate from graph building:
    - graph builder may be broad and candidate-heavy
    - verifier promotes only nodes/edges with source support
    """

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root
        self.graph_root = repo_root / "data" / "graphs"

    def verify_graph(
        self,
        seed: CompanySeed,
        *,
        limit: Optional[int] = None,
        entity_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        layout = ensure_graph_layout(self.graph_root, seed.company_id)
        graph_root = layout["graph_root"]
        summary = read_json_if_exists(graph_root / "graph_summary.json", {})
        entities = summary.get("entities") or read_json_if_exists(graph_root / "graph_entities.json", [])
        edges = summary.get("edges") or read_json_if_exists(graph_root / "graph_edges.json", [])
        claims = summary.get("claims") or read_json_if_exists(graph_root / "graph_claims.json", [])
        official_domains = [netloc(url) for url in seed.official_websites if url]

        entity_lookup = {item["entity_id"]: item for item in entities}
        claim_lookup = {item["claim_id"]: item for item in claims if item.get("claim_id")}
        edge_lookup = {item["edge_id"]: item for item in edges if item.get("edge_id")}

        targets = [
            item
            for item in entities
            if item.get("entity_type") in SERIES_ENTITY_TYPES
            and item.get("status") in {"candidate", "seeded"}
            and (entity_ids is None or item.get("entity_id") in set(entity_ids))
        ]
        if limit is not None:
            targets = targets[:limit]

        reports = []
        for entity in targets:
            report = self.verify_entity(seed, entity, edges, official_domains, graph_root)
            reports.append(report)
            if report["verified"]:
                entity["status"] = "verified"
                entity["confidence"] = max(float(entity.get("confidence") or 0), report["confidence"])
                entity["evidence_refs"] = sorted(set(entity.get("evidence_refs", []) + report["evidence_refs"]))
                entity["notes"] = append_note(entity.get("notes"), "Promoted by v3 graph verifier.")
                for edge in edges_for_target(edges, entity["entity_id"]):
                    edge["status"] = "verified"
                    edge["confidence"] = max(float(edge.get("confidence") or 0), report["confidence"])
                    edge["evidence_refs"] = sorted(set(edge.get("evidence_refs", []) + report["evidence_refs"]))
                    edge_lookup[edge["edge_id"]] = edge
            for claim in report["claims"]:
                claim_lookup[claim["claim_id"]] = claim

        updated_claims = list(claim_lookup.values())
        updated_summary = rebuild_summary(seed, entities, edges, updated_claims, reports)
        write_json(graph_root / "graph_entities.json", entities)
        write_json(graph_root / "graph_edges.json", edges)
        write_json(graph_root / "graph_claims.json", updated_claims)
        write_json(graph_root / "graph_summary.json", updated_summary)
        write_json(graph_root / "verification_summary.json", updated_summary["verification"])
        return updated_summary

    def verify_entity(
        self,
        seed: CompanySeed,
        entity: Dict[str, Any],
        edges: List[Dict[str, Any]],
        official_domains: List[str],
        graph_root: Path,
    ) -> Dict[str, Any]:
        entity_id = entity["entity_id"]
        entity_root = graph_root / "entities" / slugify(entity_id)
        entity_root.mkdir(parents=True, exist_ok=True)
        parent_edge = next((edge for edge in edges if edge.get("target_entity_id") == entity_id), {})
        parent_id = parent_edge.get("source_entity_id") or entity.get("ultimate_parent_id") or seed.company_id
        parent_name = display_name_for(parent_id, seed)
        candidates = self.build_candidates(entity, parent_name, official_domains)
        scored = score_candidates(candidates, official_domains)
        selected = select_verification_sources(select_sources(scored))
        packets = [packet for source in selected if (packet := fetch_source_packet(source))]
        signal = evaluate_support(entity, parent_name, parent_edge, selected, packets)
        claims = build_verification_claims(entity, parent_id, parent_edge, signal)

        write_json(entity_root / "url_candidates.json", [item.to_dict() for item in scored])
        write_json(entity_root / "selected_sources.json", [item.to_dict() for item in selected])
        write_json(entity_root / "source_packets.json", packets)
        report = {
            "entity_id": entity_id,
            "display_name": entity.get("display_name"),
            "verified": signal["verified"],
            "confidence": signal["confidence"],
            "support_level": signal["support_level"],
            "evidence_refs": signal["evidence_refs"],
            "selected_source_count": len(selected),
            "packet_count": len(packets),
            "claims": [item.to_dict() for item in claims],
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        write_json(entity_root / "verification_report.json", report)
        return report

    def build_candidates(
        self,
        entity: Dict[str, Any],
        parent_name: str,
        official_domains: List[str],
    ) -> List[UrlCandidate]:
        display_name = entity.get("display_name") or entity["entity_id"].replace("_", " ").title()
        queries = [
            f'{display_name} Nike official',
            f'{display_name} Nike history',
            f'{display_name} Nike Wikipedia',
            f'site:nike.com "{display_name}"',
        ]
        candidates: List[UrlCandidate] = []
        seen = set()

        for query in queries:
            for result in search_duckduckgo(query, limit=6):
                self._append_candidate(candidates, seen, result, query, display_name, parent_name, official_domains)
        for result in generated_wikipedia_candidates(display_name):
            self._append_candidate(
                candidates,
                seen,
                result,
                "generated:wikipedia_exact_alias",
                display_name,
                parent_name,
                official_domains,
            )
        for result in search_wikipedia(f"{display_name} Nike", limit=4):
            self._append_candidate(candidates, seen, result, f"wikipedia:{display_name} Nike", display_name, parent_name, official_domains)
        for result in generated_official_candidates(display_name):
            self._append_candidate(candidates, seen, result, "generated:official_series_alias", display_name, parent_name, official_domains)

        return candidates

    def _append_candidate(
        self,
        candidates: List[UrlCandidate],
        seen: set,
        result: Dict[str, str],
        query: str,
        display_name: str,
        parent_name: str,
        official_domains: List[str],
    ) -> None:
        url = (result.get("url") or "").strip()
        if not url or url in seen or not url.startswith("http"):
            return
        seen.add(url)
        source_type = classify_source_type(url, official_domains)
        role = role_for_source(source_type, url)
        blob = f"{result.get('title','')} {result.get('snippet','')} {url}".lower()
        alias_score = alias_match_score(display_name, blob)
        parent_score = alias_match_score(parent_name, blob)
        if source_type not in {"official", "wikipedia", "wikidata", "reference", "news"}:
            return
        if source_type == "wikipedia" and not wikipedia_candidate_title_relevant(display_name, parent_name, result):
            return
        if alias_score <= 0 and parent_score <= 0 and source_type != "official":
            return
        candidates.append(
            UrlCandidate(
                url=url,
                title=result.get("title") or url,
                snippet=result.get("snippet") or "",
                role=role,
                query=query,
                source_type=source_type,
                trust_policy=trust_policy_for_source_type(source_type),
                domain=netloc(url),
                score=0.0,
                selection_reason=None,
            )
        )


def generated_official_candidates(display_name: str) -> List[Dict[str, str]]:
    slug = slugify(display_name).replace("_", "-")
    query = quote_plus(display_name)
    return [
        {
            "url": f"https://www.nike.com/w?q={query}",
            "title": f"Nike search for {display_name}",
            "snippet": "Generated Nike official search URL.",
        },
        {
            "url": f"https://www.nike.com/w/{slug}",
            "title": f"Nike {display_name}",
            "snippet": "Generated Nike official collection URL candidate.",
        },
    ]


def generated_wikipedia_candidates(display_name: str) -> List[Dict[str, str]]:
    title = display_name.replace(" ", "_")
    return [
        {
            "url": f"https://en.wikipedia.org/wiki/{quote(title)}",
            "title": f"{display_name} - Wikipedia",
            "snippet": "Generated exact Wikipedia URL candidate.",
        }
    ]


def wikipedia_candidate_title_relevant(display_name: str, parent_name: str, result: Dict[str, str]) -> bool:
    title_url_blob = f"{result.get('title','')} {result.get('url','')}"
    if entity_name_supported(display_name, title_url_blob):
        return True
    return alias_match_score(parent_name, title_url_blob) > 0


def role_for_source(source_type: str, url: str) -> str:
    if source_type == "official":
        return "official_series"
    if source_type == "wikipedia":
        return "wikipedia"
    return "series_overview"


def select_verification_sources(selected: List[SelectedSource]) -> List[SelectedSource]:
    official = [item for item in selected if item.source_type == "official"][:2]
    wikipedia = [item for item in selected if item.source_type == "wikipedia"][:1]
    reference = [item for item in selected if item.source_type in {"reference", "news"}][:2]
    combined = official + wikipedia + reference
    seen = set()
    deduped = []
    for item in combined:
        if item.url in seen:
            continue
        seen.add(item.url)
        deduped.append(item)
    return deduped[:5]


def fetch_source_packet(source: SelectedSource) -> Optional[Dict[str, Any]]:
    try:
        response = requests.get(source.url, headers={"User-Agent": "Mozilla/5.0"}, timeout=18)
        response.raise_for_status()
    except requests.RequestException as exc:
        return {
            "url": source.url,
            "title": source.title,
            "source_type": source.source_type,
            "fetch_status": "failed",
            "error": str(exc),
            "text": "",
        }
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    title = soup.title.get_text(" ", strip=True) if soup.title else source.title
    meta = soup.find("meta", attrs={"name": "description"})
    description = meta.get("content", "") if meta else ""
    headings = [node.get_text(" ", strip=True) for node in soup.find_all(["h1", "h2"], limit=8)]
    paragraphs = [node.get_text(" ", strip=True) for node in soup.find_all("p", limit=18)]
    text = " ".join([title, description, *headings, *paragraphs])
    return {
        "url": source.url,
        "title": title,
        "source_type": source.source_type,
        "fetch_status": "ok",
        "description": description,
        "headings": headings,
        "paragraphs": paragraphs,
        "text": " ".join(text.split())[:5000],
    }


def evaluate_support(
    entity: Dict[str, Any],
    parent_name: str,
    parent_edge: Dict[str, Any],
    selected: List[SelectedSource],
    packets: List[Dict[str, Any]],
) -> Dict[str, Any]:
    display_name = entity.get("display_name") or entity["entity_id"]
    official_evidence_refs = []
    candidate_evidence_refs = []
    best = 0.0
    support_level = "none"
    for source, packet in zip(selected, packets):
        if packet.get("fetch_status") != "ok":
            continue
        # Only page-derived text can support a claim. Candidate metadata is generated
        # by our search stage and must not be allowed to verify itself.
        page_blob = f"{packet.get('title','')} {packet.get('description','')} {packet.get('text','')}"
        name_score = alias_match_score(display_name, page_blob)
        content_supported = entity_name_supported(display_name, page_blob)
        parent_score = alias_match_score(parent_name, page_blob)
        nike_score = alias_match_score("Nike", page_blob)
        generic_listing = is_generic_product_listing(packet)
        source_score = 0.0
        if source.source_type == "official":
            source_score += 0.44 if not generic_listing else 0.08
        elif source.source_type == "wikipedia":
            source_score += 0.36
        else:
            source_score += 0.22
        if content_supported:
            source_score += min(0.24, name_score * 0.08)
            source_score += min(0.16, max(parent_score, nike_score) * 0.06)
        else:
            source_score *= 0.65

        if source.source_type == "official" and content_supported and not generic_listing:
            support_level = "official"
            official_evidence_refs.append(source.url)
        elif source.source_type != "official" and support_level == "none" and content_supported:
            support_level = source.source_type
        if source.source_type != "official" and content_supported:
            candidate_evidence_refs.append(source.url)
        best = max(best, source_score)

    confidence = round(min(0.92, best), 2)
    verified = confidence >= 0.72 and bool(official_evidence_refs) and support_level == "official"
    if not verified and confidence >= 0.64 and support_level in {"wikipedia", "reference", "news"}:
        support_level = f"{support_level}_candidate"
    evidence_refs = ordered_unique(official_evidence_refs + candidate_evidence_refs)
    return {
        "verified": verified,
        "confidence": confidence,
        "support_level": support_level,
        "evidence_refs": evidence_refs,
        "official_evidence_refs": ordered_unique(official_evidence_refs),
        "candidate_evidence_refs": ordered_unique(candidate_evidence_refs),
    }


def is_generic_product_listing(packet: Dict[str, Any]) -> bool:
    title = str(packet.get("title") or "").strip().lower()
    description = str(packet.get("description") or "").strip().lower()
    text = str(packet.get("text") or "").strip().lower()
    generic_title = title in {"products. nike.com", "products", "nike.com"}
    generic_description = description.startswith("find products at nike.com")
    generic_text = "all products" in text and "find a store" in text and "order status" in text
    return generic_title or generic_description or generic_text


def entity_name_supported(name: str, text: str) -> bool:
    tokens = [token for token in re.split(r"[^a-z0-9]+", name.lower()) if token]
    if len(tokens) > 1:
        tokens = [token for token in tokens if token != "nike"]
    if not tokens:
        return False
    blob = text.lower()
    compact_name = "".join(tokens)
    compact_blob = re.sub(r"[^a-z0-9]+", "", blob)
    if len(compact_name) >= 4 and compact_name in compact_blob:
        return True
    return all(token_present(token, blob) for token in tokens)


def token_present(token: str, blob: str) -> bool:
    if len(token) <= 3:
        return re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", blob) is not None
    return token in blob


def build_verification_claims(
    entity: Dict[str, Any],
    parent_id: str,
    parent_edge: Dict[str, Any],
    signal: Dict[str, Any],
) -> List[GraphClaim]:
    if not signal["evidence_refs"]:
        return []
    source_url = signal["evidence_refs"][0]
    status = "verified" if signal["verified"] else "candidate"
    return [
        GraphClaim(
            claim_id=slugify(f"{entity['entity_id']}__verified_parent__{source_url}"),
            entity_id=entity["entity_id"],
            field_name="verified_parent_relationship",
            value={
                "parent_id": parent_id,
                "relationship_type": parent_edge.get("relationship_type"),
                "support_level": signal["support_level"],
            },
            source_url=source_url,
            status=status,
            confidence=signal["confidence"],
            evidence_text=f"Verifier support for {entity.get('display_name')} as child of {parent_id}.",
        )
    ]


def rebuild_summary(
    seed: CompanySeed,
    entities: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    claims: List[Dict[str, Any]],
    reports: List[Dict[str, Any]],
) -> Dict[str, Any]:
    lookup = {}
    for entity in entities:
        for name in {entity["entity_id"], entity.get("display_name") or "", entity.get("canonical_name") or ""}:
            normalized = slugify(str(name))
            if normalized:
                lookup[normalized] = entity["entity_id"]
    return {
        "schema_version": "logo_schema_v3_brand_graph",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "graph_id": seed.company_id,
        "root_entity_id": seed.company_id,
        "entity_count": len(entities),
        "edge_count": len(edges),
        "claim_count": len(claims),
        "entity_type_counts": count_by(entities, "entity_type"),
        "status_counts": count_by(entities, "status"),
        "relationship_type_counts": count_by(edges, "relationship_type"),
        "lookup_by_name": lookup,
        "verification": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "target_count": len(reports),
            "verified_count": sum(1 for item in reports if item.get("verified")),
            "candidate_supported_count": sum(1 for item in reports if item.get("evidence_refs") and not item.get("verified")),
            "reports": reports,
        },
        "entities": entities,
        "edges": edges,
        "claims": claims,
    }


def edges_for_target(edges: Iterable[Dict[str, Any]], target_id: str) -> List[Dict[str, Any]]:
    return [edge for edge in edges if edge.get("target_entity_id") == target_id]


def display_name_for(entity_id: str, seed: CompanySeed) -> str:
    if entity_id == seed.company_id:
        return seed.company_name
    return entity_id.replace("_", " ").title()


def alias_match_score(name: str, text: str) -> int:
    tokens = [token for token in re.split(r"[^a-z0-9]+", name.lower()) if len(token) >= 2]
    blob = text.lower()
    if not tokens:
        return 0
    score = sum(1 for token in tokens if token in blob)
    compact_name = re.sub(r"[^a-z0-9]+", "", name.lower())
    compact_blob = re.sub(r"[^a-z0-9]+", "", blob)
    if compact_name and compact_name in compact_blob:
        score += 2
    return score


def append_note(existing: Optional[str], note: str) -> str:
    if not existing:
        return note
    if note in existing:
        return existing
    return f"{existing} {note}"


def count_by(items: List[Dict[str, Any]], field_name: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for item in items:
        key = str(item.get(field_name) or "unknown")
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def ordered_unique(items: Iterable[str]) -> List[str]:
    seen = set()
    output = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        output.append(item)
    return output
