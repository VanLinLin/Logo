#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


NIKE_LIFECYCLE_OVERRIDES: Dict[str, Dict[str, Any]] = {
    "nike": {
        "start_year": 1964,
        "end_year": None,
        "role": "parent_brand",
        "ownership_status": "parent",
        "confidence": "curated",
        "note": "Parent/core brand, originally Blue Ribbon Sports before becoming Nike.",
    },
    "jordan_brand": {
        "start_year": 1984,
        "end_year": None,
        "role": "owned_brand",
        "ownership_status": "current",
        "confidence": "curated",
        "note": "Nike-created basketball brand line that grew from the Michael Jordan partnership.",
    },
    "converse": {
        "start_year": 2003,
        "end_year": None,
        "role": "owned_brand",
        "ownership_status": "current",
        "confidence": "curated",
        "note": "Acquired by Nike in 2003 and still reported separately as Converse.",
    },
    "cole_haan": {
        "start_year": 1988,
        "end_year": 2013,
        "role": "former_owned_brand",
        "ownership_status": "ended",
        "confidence": "curated",
        "note": "Former Nike-owned footwear brand; sale completed in fiscal 2013.",
    },
    "hurley_international": {
        "start_year": 2002,
        "end_year": 2019,
        "role": "former_owned_brand",
        "ownership_status": "ended",
        "confidence": "curated",
        "note": "Former Nike-owned surf brand; sold to Bluestar Alliance.",
    },
    "umbro": {
        "start_year": 2008,
        "end_year": 2012,
        "role": "former_owned_brand",
        "ownership_status": "ended",
        "confidence": "curated",
        "note": "Former Nike-owned football brand; sold to Iconix.",
    },
    "nike_vision": {
        "start_year": 1999,
        "end_year": None,
        "role": "licensed_product_line",
        "ownership_status": "licensed",
        "confidence": "curated",
        "note": "Nike eyewear line/license, not a standalone owned subsidiary.",
    },
    "rtfkt": {
        "start_year": 2021,
        "end_year": 2025,
        "role": "acquired_brand",
        "ownership_status": "uncertain_or_inactive",
        "confidence": "needs_review",
        "note": "Acquired by Nike in 2021; later closure/sale status needs stricter verification.",
    },
}

LOGO_URL_OVERRIDES: Dict[str, Dict[str, str]] = {
    "jordan_brand": {
        "url": "https://upload.wikimedia.org/wikipedia/en/thumb/3/37/Jumpman_logo.svg/330px-Jumpman_logo.svg.png",
        "source": "wikipedia_summary_fallback",
        "note": "Jordan Brand Wikidata has no P154 logo image; fallback uses the Air Jordan page thumbnail.",
    },
    "rtfkt": {
        "url": "https://rtfkt.com/favicon.ico",
        "source": "official_favicon_fallback",
        "note": "Temporary favicon fallback until a verified RTFKT logo asset is resolved.",
    },
}


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def clean_text(value: Optional[Any]) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def short_text(value: Optional[Any], limit: int = 220) -> str:
    text = clean_text(value)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "..."


def load_or_resolve_logo_asset(brand_id: str, item: Dict[str, Any], profile: Dict[str, Any], brand_root: Path) -> Dict[str, Any]:
    cache_path = brand_root / "logo_asset.json"
    cached = load_json(cache_path, {})
    if cached.get("url"):
        return cached

    override = LOGO_URL_OVERRIDES.get(brand_id)
    if override:
        asset = {
            "url": override["url"],
            "source": override["source"],
            "license_context": "remote reference; verify trademark/media rights before redistribution",
            "note": override.get("note", ""),
        }
        cache_path.write_text(json.dumps(asset, ensure_ascii=False, indent=2), encoding="utf-8")
        return asset

    wikidata_id = item.get("wikidata_id") or profile.get("wikidata_id")
    filename = fetch_wikidata_logo_filename(wikidata_id) if wikidata_id else None
    if filename:
        asset = {
            "url": commons_special_file_url(filename),
            "source": "wikidata_p154",
            "wikidata_id": wikidata_id,
            "filename": filename,
            "license_context": "remote Wikimedia/Commons reference; verify trademark/media rights before redistribution",
            "note": "Resolved from Wikidata logo image property (P154).",
        }
        cache_path.write_text(json.dumps(asset, ensure_ascii=False, indent=2), encoding="utf-8")
        return asset

    asset = {
        "url": "",
        "source": "unresolved",
        "wikidata_id": wikidata_id,
        "license_context": "no logo asset resolved",
        "note": "No Wikidata P154 logo image was found.",
    }
    cache_path.write_text(json.dumps(asset, ensure_ascii=False, indent=2), encoding="utf-8")
    return asset


def fetch_wikidata_logo_filename(wikidata_id: str) -> Optional[str]:
    url = f"https://www.wikidata.org/wiki/Special:EntityData/{urllib.parse.quote(wikidata_id)}.json"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Logo_v3 demo builder (local research prototype)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None
    entity = data.get("entities", {}).get(wikidata_id, {})
    for claim in entity.get("claims", {}).get("P154", []) or []:
        value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def commons_special_file_url(filename: str) -> str:
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(filename.replace(' ', '_'))}"


def build_company_payload(company_root: Path) -> Dict[str, Any]:
    company = load_json(company_root / "company.json", {})
    company_knowledge = load_json(company_root / "company_knowledge.json", {})
    registry = load_json(company_root / "brand_registry.json", [])
    relationships = load_json(company_root / "relationships.json", [])
    brands_root = company_root / "brands"

    brand_payloads: List[Dict[str, Any]] = []
    for item in company_knowledge.get("brands", []):
        brand_id = item["brand_id"]
        brand_root = brands_root / brand_id
        profile = load_json(brand_root / "brand_profile.json", {})
        narrative = load_json(brand_root / "brand_narrative.json", {})
        review_packet = load_json(brand_root / "review_packet.json", {})
        selected_sources = load_json(brand_root / "selected_sources.json", [])
        verified_claims = load_json(brand_root / "verified_claims.json", [])
        candidate_claims = load_json(brand_root / "candidate_claims.json", [])
        conflicts = load_json(brand_root / "conflicts.json", [])
        crawl_summary = load_json(brand_root / "crawl_summary.json", {})
        crawl_packets = load_json(brand_root / "crawl_packets.json", [])
        logo_asset = load_or_resolve_logo_asset(brand_id, item, profile, brand_root)
        timeline = build_brand_timeline(brand_id, item.get("display_name") or brand_id, narrative, verified_claims, candidate_claims)

        brand_payloads.append(
            {
                "brand_id": brand_id,
                "display_name": item.get("display_name") or profile.get("display_name") or brand_id,
                "status": item.get("status"),
                "matched": item.get("matched"),
                "wikidata_id": item.get("wikidata_id"),
                "wikipedia_title": item.get("wikipedia_title"),
                "logo_history_url": item.get("logo_history_url"),
                "logo_asset": logo_asset,
                "profile": profile,
                "narrative": narrative,
                "review": review_packet,
                "selected_sources": selected_sources,
                "verified_claims": verified_claims,
                "candidate_claims": candidate_claims,
                "conflicts": conflicts,
                "crawl_summary": crawl_summary,
                "crawl_packets": crawl_packets,
                "timeline": timeline,
                "brand_root": str(brand_root),
            }
        )

    company_timeline = build_company_timeline(brand_payloads)
    tree = build_brand_tree(company_knowledge, registry, relationships)
    lifecycles = build_brand_lifecycles(company_knowledge, brand_payloads, registry, relationships)
    stats = build_stats(company_knowledge, brand_payloads)

    company_entity = company.get("company_entity", {})
    return {
        "company": {
            "company_id": company_knowledge.get("company_id") or company_entity.get("company_id"),
            "name": company_knowledge.get("company_name") or company_entity.get("display_name") or company_entity.get("canonical_name"),
            "summary": company_entity.get("company_summary") or "Company-level history is currently synthesized from the main brand and sub-brand timelines.",
            "wikidata_id": company_entity.get("wikidata_id"),
            "wikipedia_title": company_entity.get("wikipedia_title"),
            "official_websites": company_entity.get("official_websites", []),
        },
        "stats": stats,
        "brands": brand_payloads,
        "registry": registry,
        "relationships": relationships,
        "tree": tree,
        "lifecycles": lifecycles,
        "company_timeline": company_timeline,
    }


def build_brand_timeline(
    brand_id: str,
    display_name: str,
    narrative: Dict[str, Any],
    verified_claims: List[Dict[str, Any]],
    candidate_claims: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    seen = set()
    for event in narrative.get("history_timeline", []) or []:
        add_timeline_event(events, seen, brand_id, display_name, event, "narrative")
    for claim in [*verified_claims, *candidate_claims]:
        if claim.get("field_name") != "timeline_event" or not isinstance(claim.get("value"), dict):
            continue
        add_timeline_event(events, seen, brand_id, display_name, claim["value"], claim.get("status") or "claim")
    events.sort(key=lambda item: (item.get("year") is None, item.get("year") or 9999, item.get("brand"), item.get("title") or ""))
    return events


def add_timeline_event(
    events: List[Dict[str, Any]],
    seen: set,
    brand_id: str,
    display_name: str,
    event: Dict[str, Any],
    source_layer: str,
) -> None:
    year = event.get("year")
    title = event.get("title") or event.get("event_type") or "Untitled event"
    key = (brand_id, year, title)
    if key in seen:
        return
    seen.add(key)
    events.append(
        {
            "brand_id": brand_id,
            "brand": display_name,
            "year": year,
            "type": event.get("event_type") or event.get("type"),
            "title": title,
            "description": clean_text(event.get("description")),
            "source_url": event.get("source_url") or event.get("evidence_locator"),
            "source_layer": source_layer,
        }
    )


def build_company_timeline(brands: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for brand in brands:
        events.extend(brand["timeline"])
    events.sort(key=lambda item: (item.get("year") is None, item.get("year") or 9999, item.get("brand"), item.get("title") or ""))
    return events


def build_brand_tree(company_knowledge: Dict[str, Any], registry: List[Dict[str, Any]], relationships: List[Dict[str, Any]]) -> Dict[str, Any]:
    company_id = company_knowledge.get("company_id")
    registry_by_id = {item.get("brand_id"): item for item in registry}
    children = []
    for brand in company_knowledge.get("brands", []):
        brand_id = brand.get("brand_id")
        registry_item = registry_by_id.get(brand_id, {})
        rel = next((item for item in relationships if item.get("target_entity_id") == brand_id), {})
        children.append(
            {
                "id": brand_id,
                "label": brand.get("display_name") or registry_item.get("display_name") or brand_id,
                "status": brand.get("status"),
                "relationship": rel.get("relationship_type") or registry_item.get("relationship_hint"),
                "brand_type": registry_item.get("brand_type"),
            }
        )
    return {"id": company_id, "label": company_knowledge.get("company_name"), "children": children}


def build_brand_lifecycles(
    company_knowledge: Dict[str, Any],
    brands: List[Dict[str, Any]],
    registry: List[Dict[str, Any]],
    relationships: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    registry_by_id = {item.get("brand_id"): item for item in registry}
    relationships_by_target = {item.get("target_entity_id"): item for item in relationships}
    current_year = datetime.now().year
    lifecycles = []
    for index, brand in enumerate(brands):
        brand_id = brand.get("brand_id")
        registry_item = registry_by_id.get(brand_id, {})
        relationship = relationships_by_target.get(brand_id, {})
        override = NIKE_LIFECYCLE_OVERRIDES.get(brand_id, {})
        inferred = infer_lifecycle_from_timeline(brand)
        start_year = override.get("start_year") or inferred.get("start_year")
        end_year = override.get("end_year") if "end_year" in override else inferred.get("end_year")
        ownership_status = override.get("ownership_status") or ("ended" if end_year else "current")
        role = override.get("role") or registry_item.get("brand_type") or relationship.get("relationship_type") or "related_brand"
        if not start_year:
            years = [event.get("year") for event in brand.get("timeline", []) if isinstance(event.get("year"), int)]
            start_year = min(years) if years else current_year
        lifecycles.append(
            {
                "id": brand_id,
                "label": brand.get("display_name") or registry_item.get("display_name") or brand_id,
                "start_year": start_year,
                "end_year": end_year,
                "display_end_year": end_year or current_year,
                "role": role,
                "ownership_status": ownership_status,
                "confidence": override.get("confidence") or inferred.get("confidence") or "inferred",
                "relationship": relationship.get("relationship_type") or registry_item.get("relationship_hint"),
                "logo_asset": brand.get("logo_asset", {}),
                "note": override.get("note") or inferred.get("note") or "",
                "row": index,
            }
        )
    lifecycles.sort(
        key=lambda item: (
            item["ownership_status"] not in {"parent", "current"},
            item["start_year"],
            item["label"],
        )
    )
    return lifecycles


def infer_lifecycle_from_timeline(brand: Dict[str, Any]) -> Dict[str, Any]:
    nike_start_words = ("acquired", "purchased", "bought", "sold to nike", "subsidiary of nike", "created by nike")
    nike_end_words = ("sold", "sale", "divest", "divested", "ceasing operations", "shut down", "shutdown")
    start_year = None
    end_year = None
    for event in brand.get("timeline", []) or []:
        text = " ".join(clean_text(event.get(key)).lower() for key in ("title", "description", "type", "source_layer"))
        years = [int(value) for value in re.findall(r"\b(?:18|19|20)\d{2}\b", text)]
        if event.get("year"):
            years.append(int(event["year"]))
        if "nike" in text and any(word in text for word in nike_start_words) and years:
            start_year = max(years) if start_year is None else min(start_year, max(years))
        if "nike" in text and any(word in text for word in nike_end_words) and years:
            end_year = max(years) if end_year is None else min(end_year, max(years))
    return {
        "start_year": start_year,
        "end_year": end_year,
        "confidence": "heuristic" if start_year or end_year else "low",
        "note": "Inferred from timeline text; should be verified before treating as final.",
    }


def build_stats(company_knowledge: Dict[str, Any], brands: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "brand_count": company_knowledge.get("brand_count", len(brands)),
        "brands_succeeded": company_knowledge.get("brands_succeeded"),
        "brands_failed": company_knowledge.get("brands_failed"),
        "ok_count": sum(1 for brand in brands if brand.get("status") == "ok"),
        "partial_count": sum(1 for brand in brands if brand.get("status") == "partial"),
        "verified_claims": sum(len(brand.get("verified_claims", [])) for brand in brands),
        "candidate_claims": sum(len(brand.get("candidate_claims", [])) for brand in brands),
        "conflicts": sum(len(brand.get("conflicts", [])) for brand in brands),
        "timeline_events": sum(len(brand.get("timeline", [])) for brand in brands),
    }


def render_html(payload: Dict[str, Any]) -> str:
    data_json = json.dumps(payload, ensure_ascii=False)
    safe_data_json = data_json.replace("</", "<\\/")
    title = html.escape(f"{payload['company']['name']} Brand Knowledge Dashboard")
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    :root {{
      --ink: #14110f;
      --muted: #6f665c;
      --paper: #fbf5ea;
      --panel: rgba(255, 252, 245, 0.82);
      --line: rgba(20, 17, 15, 0.12);
      --black: #171717;
      --clay: #c86338;
      --moss: #586a4d;
      --gold: #e4b44b;
      --blue: #2e5f78;
      --shadow: 0 26px 70px rgba(29, 24, 18, 0.16);
      --radius: 24px;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      color: var(--ink);
      font-family: ui-sans-serif, "Avenir Next", "Segoe UI", "Noto Sans TC", sans-serif;
      background:
        radial-gradient(circle at 10% 10%, rgba(228,180,75,.34), transparent 28%),
        radial-gradient(circle at 90% 0%, rgba(46,95,120,.18), transparent 32%),
        linear-gradient(135deg, #f8eddd 0%, #f6f2ea 46%, #e8dac7 100%);
      min-height: 100vh;
    }}
    .shell {{ max-width: 1500px; margin: 0 auto; padding: 26px 18px 56px; }}
    .hero {{
      position: relative;
      overflow: hidden;
      display: grid;
      grid-template-columns: minmax(0, 1.15fr) minmax(340px, .85fr);
      gap: 28px;
      padding: 34px;
      border-radius: 36px;
      background:
        linear-gradient(120deg, rgba(255,255,255,.76), rgba(255,246,229,.82)),
        repeating-linear-gradient(90deg, rgba(20,17,15,.035) 0 1px, transparent 1px 18px);
      border: 1px solid rgba(255,255,255,.68);
      box-shadow: var(--shadow);
    }}
    .hero:after {{
      content: "";
      position: absolute;
      width: 420px;
      height: 420px;
      right: -160px;
      bottom: -180px;
      border-radius: 50%;
      background: radial-gradient(circle, rgba(200,99,56,.34), transparent 62%);
      pointer-events: none;
    }}
    .eyebrow {{ margin: 0 0 10px; letter-spacing: .18em; text-transform: uppercase; font-size: 12px; color: var(--muted); }}
    h1 {{ margin: 0; font-family: Georgia, "Noto Serif TC", serif; font-size: clamp(2.8rem, 6vw, 5.8rem); line-height: .92; letter-spacing: -.06em; }}
    .hero p {{ max-width: 78ch; color: #2f2a25; line-height: 1.8; }}
    .metric-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }}
    .metric, .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
      backdrop-filter: blur(10px);
    }}
    .metric {{ padding: 16px; }}
    .metric span {{ display: block; color: var(--muted); font-size: 11px; letter-spacing: .14em; text-transform: uppercase; }}
    .metric strong {{ display: block; margin-top: 8px; font-size: 1.35rem; }}
    .logo-mark {{
      display: inline-grid;
      place-items: center;
      width: 56px;
      height: 56px;
      border-radius: 16px;
      background: rgba(255,255,255,.72);
      border: 1px solid var(--line);
      box-shadow: 0 10px 28px rgba(20,17,15,.10);
      overflow: hidden;
    }}
    .logo-mark img {{ max-width: 82%; max-height: 72%; object-fit: contain; display: block; filter: saturate(.95); }}
    .logo-mark.empty {{ color: var(--muted); font-family: Georgia, "Noto Serif TC", serif; font-weight: 800; }}
    .brand-heading {{ display: flex; align-items: center; gap: 14px; margin-bottom: 12px; }}
    .brand-heading h2 {{ margin: 0; }}
    #brandTitle {{ display: flex; align-items: center; gap: 14px; }}
    #brandTitle .logo-mark {{ flex: 0 0 auto; }}
    .layout {{ display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 18px; margin-top: 20px; }}
    .panel {{ padding: 20px; }}
    .panel h2, .panel h3 {{ margin: 0 0 14px; font-family: Georgia, "Noto Serif TC", serif; letter-spacing: -.02em; }}
    .tabs {{ display: grid; gap: 8px; }}
    .tab {{
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 16px;
      background: rgba(255,255,255,.48);
      color: var(--ink);
      padding: 12px 13px;
      text-align: left;
      cursor: pointer;
      font: inherit;
      transition: transform .16s ease, background .16s ease;
    }}
    .tab:hover {{ transform: translateX(3px); }}
    .tab.active {{ background: var(--black); color: white; }}
    .tab small {{ display: block; margin-top: 5px; opacity: .72; }}
    .tab-main {{ display: flex; align-items: center; gap: 10px; }}
    .tab .logo-mark {{ width: 38px; height: 38px; border-radius: 12px; flex: 0 0 auto; }}
    .tab.active .logo-mark {{ background: rgba(255,255,255,.94); color: var(--black); }}
    .grid-2 {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(330px, .7fr); gap: 18px; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 0; }}
    .chip {{ display: inline-flex; padding: 7px 10px; border-radius: 999px; background: rgba(20,17,15,.07); color: #2d2925; font-size: .86rem; }}
    .chip.ok {{ background: rgba(88,106,77,.16); color: #38462f; }}
    .chip.partial {{ background: rgba(200,99,56,.16); color: #7a381e; }}
    .timeline {{ position: relative; display: grid; gap: 12px; }}
    .event {{
      display: grid;
      grid-template-columns: 72px minmax(0, 1fr);
      gap: 14px;
      padding: 14px;
      border-radius: 18px;
      background: rgba(255,255,255,.52);
      border: 1px solid rgba(20,17,15,.09);
    }}
    .year {{ font-weight: 800; color: var(--clay); }}
    .event-title {{ font-weight: 750; }}
    .event-meta {{ color: var(--muted); font-size: .88rem; margin-top: 4px; }}
    .tree {{ display: grid; gap: 10px; }}
    .tree-root {{ padding: 12px 14px; border-radius: 16px; background: var(--black); color: white; font-weight: 800; }}
    .tree-child {{ margin-left: 18px; padding: 10px 12px; border-left: 3px solid var(--gold); background: rgba(255,255,255,.45); border-radius: 12px; }}
    .life-wrap {{ overflow-x: auto; padding-bottom: 4px; }}
    .life-chart {{ min-width: 860px; display: grid; gap: 10px; }}
    .life-axis, .life-row {{ display: grid; grid-template-columns: 168px minmax(640px, 1fr); gap: 14px; align-items: center; }}
    .life-axis-track, .life-track {{ position: relative; }}
    .life-axis-track {{ height: 28px; border-bottom: 1px solid var(--line); color: var(--muted); font-size: .78rem; }}
    .life-tick {{ position: absolute; transform: translateX(-50%); bottom: 3px; white-space: nowrap; }}
    .life-tick:before {{ content: ""; position: absolute; left: 50%; bottom: -6px; width: 1px; height: 8px; background: var(--line); }}
    .life-label strong {{ display: block; }}
    .life-label small {{ color: var(--muted); }}
    .life-label {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
    .life-label .logo-mark {{ width: 40px; height: 40px; border-radius: 13px; flex: 0 0 auto; }}
    .life-label-text {{ min-width: 0; }}
    .life-track {{ height: 38px; border-radius: 999px; background: rgba(20,17,15,.055); overflow: hidden; }}
    .life-bar {{
      position: absolute;
      top: 7px;
      height: 24px;
      left: calc(var(--start) * 1%);
      width: max(12px, calc(var(--span) * 1%));
      border-radius: 999px;
      background: linear-gradient(90deg, var(--black), var(--blue));
      box-shadow: 0 8px 18px rgba(20,17,15,.16);
    }}
    .life-bar.ended {{ background: linear-gradient(90deg, #8d6d4a, #c86338); }}
    .life-bar.licensed {{ background: linear-gradient(90deg, var(--moss), var(--gold)); }}
    .life-bar.uncertain_or_inactive {{ background: repeating-linear-gradient(45deg, #83502d 0 10px, #d0a35c 10px 20px); }}
    .life-range {{ position: absolute; left: calc(var(--end) * 1% + 8px); top: 9px; color: var(--muted); font-size: .78rem; white-space: nowrap; }}
    .helper {{ color: var(--muted); line-height: 1.7; margin-top: -6px; }}
    .claim-list {{ display: grid; gap: 10px; max-height: 420px; overflow: auto; padding-right: 4px; }}
    .claim {{ padding: 12px; border: 1px solid var(--line); border-radius: 14px; background: rgba(255,255,255,.48); }}
    .claim strong {{ display: block; margin-bottom: 5px; }}
    .claim code {{ white-space: pre-wrap; word-break: break-word; color: #443f38; }}
    a {{ color: var(--blue); }}
    .section-stack {{ display: grid; gap: 18px; }}
    .source-list {{ display: grid; gap: 8px; }}
    .source-list a {{ display: block; word-break: break-word; }}
    @media (max-width: 980px) {{
      .hero, .layout, .grid-2 {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="shell">
    <section class="hero">
      <div>
        <p class="eyebrow">Company Brand Knowledge Base</p>
        <h1 id="companyName"></h1>
        <p id="companySummary"></p>
        <div class="chips" id="companyLinks"></div>
      </div>
      <div class="metric-grid" id="metrics"></div>
    </section>

    <section class="layout">
      <aside class="panel">
        <h2>子品牌</h2>
        <div class="tabs" id="brandTabs"></div>
      </aside>
      <main class="section-stack">
        <section class="panel">
          <h2>品牌生命週期圖</h2>
          <p class="helper">主幹代表公司/母品牌；分支從加入或建立年份開始，若出售、停止或不再屬於該公司，線段會停在結束年份。</p>
          <div class="life-wrap">
            <div class="life-chart" id="brandLifecycle"></div>
          </div>
        </section>

        <section class="grid-2">
          <div class="panel">
            <h2>公司總時間線</h2>
            <div class="timeline" id="companyTimeline"></div>
          </div>
          <div class="panel">
            <h2>品牌樹</h2>
            <div class="tree" id="brandTree"></div>
          </div>
        </section>

        <section class="grid-2">
          <div class="panel">
            <h2 id="brandTitle"></h2>
            <div class="chips" id="brandChips"></div>
            <p id="brandNarrative"></p>
            <h3>品牌時間線</h3>
            <div class="timeline" id="brandTimeline"></div>
          </div>
          <div class="panel">
            <h2>審核狀態</h2>
            <div class="chips" id="reviewFlags"></div>
            <h3>Crawl Summary</h3>
            <div id="crawlSummary"></div>
          </div>
        </section>

        <section class="grid-2">
          <div class="panel">
            <h2>Verified Claims</h2>
            <div class="claim-list" id="verifiedClaims"></div>
          </div>
          <div class="panel">
            <h2>Candidate / Conflicts</h2>
            <h3>Candidate Claims</h3>
            <div class="claim-list" id="candidateClaims"></div>
            <h3>Conflicts</h3>
            <div class="claim-list" id="conflicts"></div>
          </div>
        </section>

        <section class="panel">
          <h2>Selected Sources</h2>
          <div class="source-list" id="sources"></div>
        </section>
      </main>
    </section>
  </div>

  <script id="payload" type="application/json">{safe_data_json}</script>
  <script>
    const data = JSON.parse(document.getElementById('payload').textContent);
    let activeBrand = data.brands[0]?.brand_id;

    const esc = (value) => String(value ?? '').replace(/[&<>"']/g, ch => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[ch]));
    const short = (value, limit = 220) => {{
      const text = String(value ?? '').replace(/\\s+/g, ' ').trim();
      return text.length > limit ? text.slice(0, limit - 3).trim() + '...' : text;
    }};

    function metric(label, value) {{
      return `<div class="metric"><span>${{esc(label)}}</span><strong>${{esc(value)}}</strong></div>`;
    }}

    function chip(value, cls = '') {{
      return `<span class="chip ${{cls}}">${{esc(value)}}</span>`;
    }}

    function logoMark(item, cls = '') {{
      const url = item?.logo_asset?.url;
      const label = item?.label || item?.display_name || item?.id || item?.brand_id || '?';
      const initial = String(label || '?').trim().slice(0, 1).toUpperCase();
      if (!url) return `<span class="logo-mark empty ${{cls}}">${{esc(initial)}}</span>`;
      return `<span class="logo-mark ${{cls}}"><img src="${{esc(url)}}" alt="${{esc(label)}} logo" loading="lazy" referrerpolicy="no-referrer" onerror="this.closest('.logo-mark').classList.add('empty'); this.closest('.logo-mark').textContent='${{esc(initial)}}';"></span>`;
    }}

    function render() {{
      document.getElementById('companyName').textContent = data.company.name || 'Company';
      document.getElementById('companySummary').textContent = data.company.summary || '';
      document.getElementById('companyLinks').innerHTML = (data.company.official_websites || []).map(url => `<a class="chip" href="${{esc(url)}}" target="_blank">official</a>`).join('');
      document.getElementById('metrics').innerHTML = [
        metric('Brands', data.stats.brand_count),
        metric('OK / Partial', `${{data.stats.ok_count}} / ${{data.stats.partial_count}}`),
        metric('Verified Claims', data.stats.verified_claims),
        metric('Candidate Claims', data.stats.candidate_claims),
        metric('Conflicts', data.stats.conflicts),
        metric('Timeline Events', data.stats.timeline_events),
      ].join('');

      renderTabs();
      renderLifecycle();
      renderCompanyTimeline();
      renderTree();
      renderBrand();
    }}

    function renderTabs() {{
      document.getElementById('brandTabs').innerHTML = data.brands.map(brand => `
        <button class="tab ${{brand.brand_id === activeBrand ? 'active' : ''}}" onclick="activeBrand='${{esc(brand.brand_id)}}'; renderBrand(); renderTabs();">
          <div class="tab-main">
            ${{logoMark(brand)}}
            <span>
              ${{esc(brand.display_name)}}
              <small>${{esc(brand.status)}} · V:${{brand.verified_claims.length}} C:${{brand.candidate_claims.length}} X:${{brand.conflicts.length}}</small>
            </span>
          </div>
        </button>
      `).join('');
    }}

    function eventCard(event) {{
      return `<div class="event">
        <div class="year">${{esc(event.year || 'n/a')}}</div>
        <div>
          <div class="event-title">${{esc(event.title)}}</div>
          <div class="event-meta">${{esc(event.brand || '')}} · ${{esc(event.type || event.source_layer || 'event')}}</div>
          <p>${{esc(short(event.description, 260))}}</p>
        </div>
      </div>`;
    }}

    function renderCompanyTimeline() {{
      const events = data.company_timeline.slice(0, 80);
      document.getElementById('companyTimeline').innerHTML = events.length ? events.map(eventCard).join('') : '<p>目前沒有公司級時間事件。</p>';
    }}

    function renderLifecycle() {{
      const items = data.lifecycles || [];
      if (!items.length) {{
        document.getElementById('brandLifecycle').innerHTML = '<p>目前沒有品牌生命週期資料。</p>';
        return;
      }}
      const minYear = Math.min(...items.map(item => item.start_year || item.display_end_year)) - 2;
      const maxYear = Math.max(...items.map(item => item.display_end_year || item.end_year || item.start_year)) + 1;
      const span = Math.max(1, maxYear - minYear);
      const pct = year => Math.max(0, Math.min(100, ((year - minYear) / span) * 100));
      const tickStart = Math.ceil(minYear / 10) * 10;
      const ticks = [];
      for (let year = tickStart; year <= maxYear; year += 10) {{
        ticks.push(`<span class="life-tick" style="left:${{pct(year)}}%">${{year}}</span>`);
      }}
      const axis = `<div class="life-axis"><div></div><div class="life-axis-track">${{ticks.join('')}}</div></div>`;
      const rows = items.map(item => {{
        const start = item.start_year || minYear;
        const end = item.display_end_year || item.end_year || maxYear;
        const width = Math.max(1.5, pct(end) - pct(start));
        const status = esc(item.ownership_status || 'current');
        return `<div class="life-row">
          <div class="life-label">
            ${{logoMark(item)}}
            <div class="life-label-text">
              <strong>${{esc(item.label)}}</strong>
              <small>${{esc(item.role)}} · ${{status}}</small>
            </div>
          </div>
          <div class="life-track" title="${{esc(item.note || '')}}">
            <div class="life-bar ${{status}}" style="--start:${{pct(start)}}; --span:${{width}};"></div>
            <span class="life-range" style="--end:${{pct(end)}}">${{start}}${{item.end_year ? '–' + item.end_year : '–now'}}</span>
          </div>
        </div>`;
      }}).join('');
      document.getElementById('brandLifecycle').innerHTML = axis + rows;
    }}

    function renderTree() {{
      document.getElementById('brandTree').innerHTML = `
        <div class="tree-root">${{esc(data.tree.label)}}</div>
        ${{(data.tree.children || []).map(child => `<div class="tree-child"><strong>${{esc(child.label)}}</strong><br><small>${{esc(child.relationship || 'related')}} · ${{esc(child.status)}}</small></div>`).join('')}}
      `;
    }}

    function renderClaim(claim) {{
      const value = typeof claim.value === 'object' ? JSON.stringify(claim.value, null, 2) : claim.value;
      return `<div class="claim"><strong>${{esc(claim.field_name)}} <small>(${{esc(claim.source_tier || claim.status || '')}})</small></strong><code>${{esc(short(value, 520))}}</code></div>`;
    }}

    function renderBrand() {{
      const brand = data.brands.find(item => item.brand_id === activeBrand) || data.brands[0];
      if (!brand) return;
      document.getElementById('brandTitle').innerHTML = `${{logoMark(brand)}}<span>${{esc(brand.display_name)}}</span>`;
      document.getElementById('brandChips').innerHTML = [
        chip(brand.status, brand.status),
        chip(`verified ${{brand.verified_claims.length}}`),
        chip(`candidate ${{brand.candidate_claims.length}}`),
        chip(`conflicts ${{brand.conflicts.length}}`),
      ].join('');
      document.getElementById('brandNarrative').textContent =
        brand.narrative.origin_story_summary || brand.narrative.founding_purpose_summary || brand.profile.description || '尚未產生 narrative。';
      document.getElementById('brandTimeline').innerHTML = brand.timeline.length ? brand.timeline.map(eventCard).join('') : '<p>這個品牌目前沒有可排序的歷史事件。</p>';
      document.getElementById('reviewFlags').innerHTML = [
        ...(brand.review.missing_fields || []).map(item => chip(item, 'partial')),
        ...(brand.review.review_flags || []).map(item => chip(item)),
      ].join('') || '<p>沒有 review flags。</p>';
      document.getElementById('crawlSummary').innerHTML = `
        <p><strong>root:</strong> ${{esc(brand.crawl_summary.root_url || 'n/a')}}</p>
        <p><strong>backend:</strong> ${{esc(brand.crawl_summary.backend || 'n/a')}}</p>
        <p><strong>retained/dropped:</strong> ${{esc(brand.crawl_summary.retained_count || 0)}} / ${{esc(brand.crawl_summary.dropped_count || 0)}}</p>
        <p><strong>notes:</strong> ${{esc((brand.crawl_summary.backend_notes || []).join(', ') || 'none')}}</p>
      `;
      document.getElementById('verifiedClaims').innerHTML = brand.verified_claims.length ? brand.verified_claims.map(renderClaim).join('') : '<p>沒有 verified claims。</p>';
      document.getElementById('candidateClaims').innerHTML = brand.candidate_claims.length ? brand.candidate_claims.slice(0, 30).map(renderClaim).join('') : '<p>沒有 candidate claims。</p>';
      document.getElementById('conflicts').innerHTML = brand.conflicts.length ? brand.conflicts.map(renderClaim).join('') : '<p>目前沒有 conflicts。</p>';
      document.getElementById('sources').innerHTML = brand.selected_sources.map(source => `
        <a href="${{esc(source.url)}}" target="_blank">${{esc(source.role)}} · ${{esc(source.title || source.url)}}</a>
      `).join('') || '<p>沒有 selected sources。</p>';
    }}

    render();
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a Logo_v3 company dashboard.")
    parser.add_argument("--company-root", required=True, help="Path to data/companies/<company_id>")
    parser.add_argument("--output-dir", help="Output directory; defaults to <company-root>/dashboard")
    args = parser.parse_args()

    company_root = Path(args.company_root)
    output_dir = Path(args.output_dir) if args.output_dir else company_root / "dashboard"
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = build_company_payload(company_root)
    (output_dir / "index.html").write_text(render_html(payload), encoding="utf-8")
    (output_dir / "payload.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output_dir / "index.html"), "brands": len(payload["brands"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
