from __future__ import annotations

from typing import Dict, List, Optional

from .models import BrandRegistryItem, ResearchQuery


def build_company_queries(company_name: str) -> List[str]:
    return [
        f"{company_name} brand portfolio",
        f"{company_name} brands official",
        f"{company_name} acquisitions brands history",
        f"{company_name} sub brands",
        f"{company_name} house of brands",
    ]


def build_brand_research_plan(
    company_name: str,
    brand_item: BrandRegistryItem,
    entity: Dict[str, object],
) -> Dict[str, object]:
    aliases = build_brand_aliases(brand_item.display_name, entity)
    queries: List[ResearchQuery] = []

    role_templates = [
        ("official_home", "{alias} official"),
        ("official_history", "{alias} official history"),
        ("official_about", "{alias} about brand official"),
        ("founding_purpose", "{alias} founding purpose brand history"),
        ("brand_overview", "{alias} brand history"),
        ("wikipedia", "{alias} wikipedia"),
        ("logo_history", "{alias} logo history"),
        ("acquisition_context", f"{company_name} {brand_item.display_name} acquisition history"),
    ]

    for priority, alias in enumerate(aliases):
        for role, template in role_templates:
            queries.append(
                ResearchQuery(
                    role=role,
                    query=template.format(alias=alias),
                    priority=priority,
                    alias_used=alias,
                )
            )

    return {
        "brand_id": brand_item.brand_id,
        "display_name": brand_item.display_name,
        "canonical_name": entity.get("canonical_name") or brand_item.canonical_name,
        "aliases": aliases,
        "queries": [item.to_dict() for item in dedupe_queries(queries)],
    }


def build_brand_aliases(brand_name: str, entity: Dict[str, object]) -> List[str]:
    aliases: List[str] = [brand_name]
    canonical_name = entity.get("canonical_name")
    if isinstance(canonical_name, str) and canonical_name and canonical_name not in aliases:
        aliases.append(canonical_name)

    wikipedia_title = entity.get("wikipedia_title")
    if isinstance(wikipedia_title, str) and wikipedia_title:
        readable = wikipedia_title.replace("_", " ")
        if readable not in aliases:
            aliases.append(readable)
        trimmed = readable.split("(", 1)[0].strip()
        if trimmed and trimmed not in aliases:
            aliases.append(trimmed)

    description = str(entity.get("description") or "").lower()
    if brand_name.lower().endswith(" brand"):
        base_name = brand_name[:-6].strip()
        if base_name and base_name not in aliases:
            aliases.append(base_name)
        air_name = f"Air {base_name}"
        if air_name not in aliases:
            aliases.append(air_name)
    if "air jordan" in description and "Air Jordan" not in aliases:
        aliases.append("Air Jordan")

    deduped: List[str] = []
    seen = set()
    for alias in aliases:
        normalized = alias.strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(alias.strip())
    return deduped


def dedupe_queries(queries: List[ResearchQuery]) -> List[ResearchQuery]:
    seen = set()
    deduped: List[ResearchQuery] = []
    for item in queries:
        key = (item.role, item.query.lower())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped
