from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from typing import Any, Dict, List, Optional


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        stripped = value.strip()
        return stripped == "" or stripped.lower() in {"none", "null"}
    return False


def _normalize_official_website(value: Any) -> Any:
    if _is_missing(value):
        return None
    raw_value = str(value).strip()
    if "://" not in raw_value:
        raw_value = f"https://{raw_value}"
    parts = urlsplit(raw_value)
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if not netloc:
        return None
    path = parts.path.rstrip("/")
    if path == "/":
        path = ""
    return urlunsplit((scheme, netloc, path, "", ""))


def _normalize_official_websites(value: Any) -> Any:
    if _is_missing(value):
        return None
    if isinstance(value, (list, tuple, set)):
        normalized = []
        seen = set()
        for item in value:
            normalized_value = _normalize_official_website(item)
            if normalized_value is None or normalized_value in seen:
                continue
            seen.add(normalized_value)
            normalized.append(normalized_value)
        return normalized or None
    normalized = _normalize_official_website(value)
    return [normalized] if normalized is not None else None


def _canonicalize_list_value(value: Any) -> Any:
    if isinstance(value, (list, tuple, set)):
        return sorted(str(item) for item in value)
    return value


def _canonicalize_official_websites_value(value: Any) -> Any:
    if not isinstance(value, (list, tuple, set)):
        normalized = _normalize_official_website(value)
        return [normalized] if normalized is not None else None
    normalized = []
    seen = set()
    for item in value:
        normalized_item = _normalize_official_website(item)
        if normalized_item is None or normalized_item in seen:
            continue
        seen.add(normalized_item)
        normalized.append(normalized_item)
    return sorted(normalized) if normalized else None


def normalize_claim_value(field_name: str, value: Any) -> Any:
    if _is_missing(value):
        return None
    if field_name == "founding_year":
        match = re.search(r"(18\d{2}|19\d{2}|20\d{2}|21\d{2})", str(value))
        return int(match.group(1)) if match else None
    if field_name == "official_website":
        return _normalize_official_website(value)
    if field_name == "official_websites":
        return _normalize_official_websites(value)
    if field_name == "wikipedia_title":
        return str(value).strip().lower()
    return str(value).strip()


def compare_claim_against_verified(incoming: Dict[str, Any], verified: Dict[str, Any]) -> str:
    if incoming.get("field_name") != verified.get("field_name"):
        return "mismatched_field"
    if "normalized_value" not in incoming or "normalized_value" not in verified:
        return "incomplete_claim"
    if incoming["normalized_value"] is None or verified["normalized_value"] is None:
        return "incomplete_claim"
    incoming_value = incoming["normalized_value"]
    verified_value = verified["normalized_value"]
    if incoming.get("field_name") == "official_websites" or verified.get("field_name") == "official_websites":
        incoming_value = _canonicalize_official_websites_value(incoming_value)
        verified_value = _canonicalize_official_websites_value(verified_value)
    if incoming_value == verified_value:
        return "supports_verified"
    return "conflicts_with_verified"


def claim_can_promote_directly(claim: Dict[str, Any]) -> bool:
    return claim.get("source_tier") in {"verified_seed", "official"}


def route_claim(
    incoming: Dict[str, Any],
    verified: Optional[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
) -> str:
    if verified is not None:
        return compare_claim_against_verified(incoming, verified)
    for candidate in candidates:
        if candidate.get("field_name") != incoming.get("field_name"):
            continue
        if _claim_values_match(candidate.get("normalized_value"), incoming.get("normalized_value"), incoming.get("field_name")):
            return "duplicate_candidate"
    return "new_candidate"


def route_claims(
    incoming_claims: List[Dict[str, Any]],
    verified_claims: Optional[List[Dict[str, Any]]] = None,
    candidate_claims: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    verified = list(verified_claims or [])
    candidates = list(candidate_claims or [])
    conflicts: List[Dict[str, Any]] = []

    for claim in incoming_claims:
        normalized_claim = ensure_normalized_claim(claim)
        if normalized_claim.get("normalized_value") is None:
            continue
        verified_for_field = _first_claim_for_field(verified, normalized_claim.get("field_name"))
        outcome = route_claim(normalized_claim, verified_for_field, candidates)
        if outcome == "supports_verified":
            _append_supporting_source(verified_for_field, normalized_claim)
        elif outcome == "conflicts_with_verified" and verified_for_field is not None:
            conflicts.append(_build_conflict_record(normalized_claim, verified_for_field))
        elif outcome == "new_candidate":
            if verified_for_field is None and claim_can_promote_directly(normalized_claim):
                promoted = dict(normalized_claim)
                promoted["status"] = "verified"
                verified.append(promoted)
            else:
                pending = dict(normalized_claim)
                pending.setdefault("status", "pending")
                candidates.append(pending)
        elif outcome == "duplicate_candidate":
            _append_candidate_support(candidates, normalized_claim)

    return {
        "verified_claims": verified,
        "candidate_claims": candidates,
        "conflicts": conflicts,
    }


def ensure_normalized_claim(claim: Dict[str, Any]) -> Dict[str, Any]:
    normalized = dict(claim)
    field_name = normalized.get("field_name")
    if "normalized_value" not in normalized and field_name:
        normalized["normalized_value"] = normalize_claim_value(field_name, normalized.get("value"))
    normalized.setdefault("claim_id", _claim_id(normalized))
    normalized.setdefault("extracted_at_utc", datetime.now(timezone.utc).isoformat())
    normalized.setdefault("status", "pending")
    return normalized


def extract_claims_from_packet(brand_id: str, packet: Dict[str, Any]) -> List[Dict[str, Any]]:
    source_url = packet.get("url") or packet.get("source_url") or ""
    source_type = packet.get("source_type") or "unknown"
    source_tier = "official" if source_type == "official" else "review"
    text_blob = " ".join(
        str(part)
        for part in [
            packet.get("title"),
            packet.get("summary"),
            " ".join(packet.get("headings", []) or []),
            " ".join(packet.get("paragraphs", []) or []),
        ]
        if part
    )
    claims: List[Dict[str, Any]] = []

    if source_url and source_type == "official":
        claims.append(
            make_claim(
                brand_id=brand_id,
                field_name="official_website",
                value=source_url,
                claim_type="identity",
                source_url=source_url,
                source_type=source_type,
                source_tier="official",
                evidence_text=packet.get("title") or source_url,
                confidence=0.8,
            )
        )

    founding_year = normalize_claim_value("founding_year", text_blob)
    if founding_year is not None:
        claims.append(
            make_claim(
                brand_id=brand_id,
                field_name="founding_year",
                value=founding_year,
                claim_type="history",
                source_url=source_url,
                source_type=source_type,
                source_tier=source_tier,
                evidence_text=_clip_evidence(text_blob),
                confidence=0.45 if source_tier == "review" else 0.65,
            )
        )

    summary = packet.get("summary")
    if summary:
        claims.append(
            make_claim(
                brand_id=brand_id,
                field_name="origin_summary",
                value=summary,
                claim_type="narrative",
                source_url=source_url,
                source_type=source_type,
                source_tier="review",
                evidence_text=summary,
                confidence=0.45,
            )
        )

    for event in packet.get("timeline_candidates", []) or []:
        claims.append(
            make_claim(
                brand_id=brand_id,
                field_name="timeline_event",
                value=event,
                claim_type="timeline_event",
                source_url=event.get("source_url") or source_url,
                source_type=source_type,
                source_tier="review",
                evidence_text=event.get("description") or event.get("title") or "",
                confidence=0.45,
            )
        )

    return claims


def extract_claims_from_v1_brand_record(brand_id: str, brand_record: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not brand_record:
        return []
    claims: List[Dict[str, Any]] = []
    brand_entity = brand_record.get("brand_entity") or {}
    identity = brand_entity.get("brand_identity") or {}
    history = brand_entity.get("history") or {}
    source_trace = brand_entity.get("source_trace") or {}
    wikipedia_url = source_trace.get("selected_wikipedia_url") or ""

    official_websites = identity.get("official_websites")
    if official_websites:
        claims.append(
            make_claim(
                brand_id=brand_id,
                field_name="official_websites",
                value=official_websites,
                claim_type="identity",
                source_url=wikipedia_url,
                source_type="v1",
                source_tier="verified_seed",
                evidence_text="Official websites imported from v1 brand record.",
                confidence=0.8,
            )
        )

    if history.get("brand_summary"):
        claims.append(
            make_claim(
                brand_id=brand_id,
                field_name="origin_summary",
                value=history["brand_summary"],
                claim_type="narrative",
                source_url=wikipedia_url,
                source_type="v1",
                source_tier="verified_seed",
                evidence_text=history["brand_summary"],
                confidence=0.7,
            )
        )

    for item in brand_record.get("timeline_events", []) or []:
        claims.append(
            make_claim(
                brand_id=brand_id,
                field_name="timeline_event",
                value=item,
                claim_type="timeline_event",
                source_url="; ".join(item.get("source_refs", [])) if isinstance(item, dict) else wikipedia_url,
                source_type="v1",
                source_tier="verified_seed",
                evidence_text=(item.get("description") or item.get("title") or "") if isinstance(item, dict) else str(item),
                confidence=0.7,
            )
        )
    return claims


def make_claim(
    *,
    brand_id: str,
    field_name: str,
    value: Any,
    claim_type: str,
    source_url: str,
    source_type: str,
    source_tier: str,
    evidence_text: str,
    confidence: float,
) -> Dict[str, Any]:
    claim = {
        "brand_id": brand_id,
        "field_name": field_name,
        "value": value,
        "normalized_value": normalize_claim_value(field_name, value),
        "claim_type": claim_type,
        "source_url": source_url,
        "source_type": source_type,
        "source_tier": source_tier,
        "confidence": confidence,
        "evidence_text": evidence_text,
        "evidence_locator": source_url,
        "extracted_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "pending",
    }
    claim["claim_id"] = _claim_id(claim)
    return claim


def first_claim_value(candidate_claims: List[Dict[str, Any]], verified_claims: List[Dict[str, Any]], field_name: str) -> Any:
    for collection in (verified_claims, candidate_claims):
        for claim in collection:
            if claim.get("field_name") == field_name:
                return claim.get("value")
    return None


def timeline_claims_to_events(verified_claims: List[Dict[str, Any]], candidate_claims: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    seen = set()
    for claim in [*verified_claims, *candidate_claims]:
        if claim.get("field_name") != "timeline_event":
            continue
        value = claim.get("value")
        if not isinstance(value, dict):
            continue
        key = normalize_claim_value("timeline_event", value)
        if key in seen:
            continue
        seen.add(key)
        events.append(value)
    events.sort(key=lambda item: (item.get("year") is None, item.get("year") or 9999, item.get("title") or ""))
    return events


def build_review_packet_from_layers(
    *,
    verified_claims: List[Dict[str, Any]],
    candidate_claims: List[Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
    crawl_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "verified_facts": verified_claims,
        "candidate_claims": candidate_claims,
        "conflicts": conflicts,
        "crawl_summary": crawl_summary or {},
    }


def _claim_values_match(left: Any, right: Any, field_name: Optional[str]) -> bool:
    if field_name == "official_websites":
        return _canonicalize_official_websites_value(left) == _canonicalize_official_websites_value(right)
    return left == right


def _first_claim_for_field(claims: List[Dict[str, Any]], field_name: Optional[str]) -> Optional[Dict[str, Any]]:
    for claim in claims:
        if claim.get("field_name") == field_name:
            return claim
    return None


def _append_supporting_source(verified_claim: Optional[Dict[str, Any]], incoming: Dict[str, Any]) -> None:
    if verified_claim is None:
        return
    sources = verified_claim.setdefault("supporting_sources", [])
    source_url = incoming.get("source_url")
    if source_url and source_url not in sources:
        sources.append(source_url)


def _append_candidate_support(candidates: List[Dict[str, Any]], incoming: Dict[str, Any]) -> None:
    for candidate in candidates:
        if candidate.get("field_name") != incoming.get("field_name"):
            continue
        if _claim_values_match(candidate.get("normalized_value"), incoming.get("normalized_value"), incoming.get("field_name")):
            supports = candidate.setdefault("supporting_sources", [])
            source_url = incoming.get("source_url")
            if source_url and source_url not in supports:
                supports.append(source_url)
            return


def _build_conflict_record(incoming: Dict[str, Any], verified: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "conflict_id": f"{incoming.get('brand_id')}__{incoming.get('field_name')}__{abs(hash(str(incoming.get('normalized_value'))))}",
        "brand_id": incoming.get("brand_id"),
        "field_name": incoming.get("field_name"),
        "verified_value": verified.get("value"),
        "conflicting_value": incoming.get("value"),
        "verified_source_url": verified.get("source_url"),
        "conflicting_source_url": incoming.get("source_url"),
        "reason": "conflicts_with_verified",
        "evidence_text": incoming.get("evidence_text"),
    }


def _claim_id(claim: Dict[str, Any]) -> str:
    raw = f"{claim.get('brand_id')}::{claim.get('field_name')}::{claim.get('normalized_value')}::{claim.get('source_url')}"
    return re.sub(r"[^a-zA-Z0-9_]+", "_", raw).strip("_").lower()[:180]


def _clip_evidence(text: str, limit: int = 500) -> str:
    return " ".join(text.split())[:limit]
