from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class CompanySeed:
    company_name: str
    company_id: str
    wikidata_id: Optional[str] = None
    wikipedia_title: Optional[str] = None
    official_websites: List[str] = field(default_factory=list)
    priority_brands: List[str] = field(default_factory=list)
    notes: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SourceRecord:
    source_id: str
    url: str
    source_type: str
    source_modality: str
    trust_policy: str
    title: Optional[str] = None
    language_hint: Optional[str] = None
    local_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceRecord:
    evidence_id: str
    entity_type: str
    entity_id: str
    field_path: str
    claim_text: str
    source_id: str
    evidence_text: str
    evidence_locator: Optional[str] = None
    confidence: Optional[float] = None
    verification_status: str = "unreviewed"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BrandRegistryItem:
    brand_id: str
    company_id: str
    canonical_name: str
    display_name: str
    brand_type: str
    status: str = "candidate"
    relationship_hint: Optional[str] = None
    official_websites: List[str] = field(default_factory=list)
    discovery_notes: Optional[str] = None
    source_refs: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BrandRelationship:
    relationship_id: str
    source_entity_id: str
    target_entity_id: str
    relationship_type: str
    confidence: Optional[float] = None
    status: str = "candidate"
    source_refs: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ResearchQuery:
    role: str
    query: str
    priority: int = 0
    alias_used: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class UrlCandidate:
    url: str
    title: str
    snippet: str
    role: str
    query: str
    source_type: str
    trust_policy: str
    domain: str
    score: float = 0.0
    selection_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SelectedSource:
    role: str
    url: str
    title: str
    source_type: str
    trust_policy: str
    score: float
    selection_reason: str
    query: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ClaimRecord:
    claim_id: str
    brand_id: str
    field_name: str
    value: Any
    normalized_value: Any
    claim_type: str
    source_url: str
    source_type: str
    source_tier: str
    confidence: float
    evidence_text: str
    evidence_locator: Optional[str] = None
    status: str = "pending"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ConflictRecord:
    conflict_id: str
    brand_id: str
    field_name: str
    verified_value: Any
    conflicting_value: Any
    verified_source_url: Optional[str]
    conflicting_source_url: str
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
