from __future__ import annotations

from typing import Dict, List

from .models import SelectedSource, UrlCandidate


ROLE_HINTS = {
    "official_home": ("official", "home", "brand", "company"),
    "official_series": ("official", "nike", "collection", "shoes", "launch", "product", "brand"),
    "official_history": ("history", "heritage", "our story", "about"),
    "official_about": ("about", "brand", "company", "mission"),
    "founding_purpose": ("founded", "history", "story", "mission", "origin"),
    "brand_overview": ("brand", "history", "overview", "company"),
    "wikipedia": ("wikipedia",),
    "logo_history": ("logo", "branding", "evolution", "history"),
    "series_overview": ("nike", "history", "overview", "shoes", "sneaker", "brand"),
    "acquisition_context": ("acquisition", "acquires", "acquired", "announcement", "newsroom"),
}


def score_candidates(candidates: List[UrlCandidate], official_domains: List[str]) -> List[UrlCandidate]:
    scored: List[UrlCandidate] = []
    for item in candidates:
        blob = f"{item.title} {item.snippet} {item.url}".lower()
        score = 0.0

        if item.source_type == "official":
            score += 8.0
        elif item.source_type == "wikipedia":
            score += 7.0
        elif item.source_type == "wikidata":
            score += 6.0
        elif item.source_type == "logo_history":
            score += 6.5
        elif item.source_type == "reference":
            score += 3.0
        elif item.source_type == "news":
            score += 2.5
        else:
            score -= 10.0

        for token in ROLE_HINTS.get(item.role, ()):
            if token in blob:
                score += 1.2

        if item.role == "wikipedia" and "wikipedia.org/wiki/" in item.url.lower():
            score += 6.0
        if item.role == "logo_history" and item.source_type == "logo_history":
            score += 5.0
        if item.role.startswith("official") and item.source_type == "official":
            score += 4.0

        if official_domains and any(item.domain == domain or item.domain.endswith(f".{domain}") for domain in official_domains):
            score += 2.5

        if item.trust_policy == "review":
            score -= 0.5
        if item.trust_policy == "block":
            score -= 20.0

        item.score = round(score, 2)
        item.selection_reason = build_selection_reason(item, blob)
        scored.append(item)

    scored.sort(key=lambda item: item.score, reverse=True)
    return scored


def select_sources(candidates: List[UrlCandidate]) -> List[SelectedSource]:
    selected_by_role: Dict[str, SelectedSource] = {}
    for item in candidates:
        if item.trust_policy == "block":
            continue
        selected = selected_by_role.get(item.role)
        current = SelectedSource(
            role=item.role,
            url=item.url,
            title=item.title,
            source_type=item.source_type,
            trust_policy=item.trust_policy,
            score=item.score,
            selection_reason=item.selection_reason or "ranked_candidate",
            query=item.query,
        )
        if selected is None or current.score > selected.score:
            selected_by_role[item.role] = current

    selected = list(selected_by_role.values())
    selected.sort(key=lambda item: (-item.score, item.role, item.url))
    return selected


def build_selection_reason(item: UrlCandidate, blob: str) -> str:
    reasons: List[str] = [f"role:{item.role}", f"type:{item.source_type}"]
    for token in ROLE_HINTS.get(item.role, ()):
        if token in blob:
            reasons.append(f"hit:{token}")
    return ", ".join(reasons)
