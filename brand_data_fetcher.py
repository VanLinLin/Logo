#!/usr/bin/env python3
"""
Brand schema fetcher using Crawl4AI + Wikidata.

Current goal:
  - fetch a brand page set with Crawl4AI
  - build a schema-aligned brand record
  - prioritize brand history and logo version history

This script currently focuses on the schema discussion stage:
  - brand_entity
  - logo_variants
  - timeline_events
  - source_trace

Examples:
    conda run -n logo python brand_data_fetcher.py \
        --brand "Apple" \
        --wikidata-id Q312 \
        --wikipedia-title Apple_Inc. \
        --output apple_brand_schema.json

    conda run -n logo python brand_data_fetcher.py \
        --batch brands_3c.json \
        --output brand_schema_records.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag
from crawl4ai import (
    AsyncWebCrawler,
    BrowserConfig,
    CacheMode,
    CrawlerRunConfig,
    LLMConfig,
    LLMExtractionStrategy,
)


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"

BROWSER_CFG = BrowserConfig(headless=True, java_script_enabled=True)
CRAWL_CFG = CrawlerRunConfig(cache_mode=CacheMode.ENABLED)

RISK_TAG_VOCAB = [
    "tobacco",
    "alcohol",
    "gambling",
    "adult_content",
    "political",
    "religious",
    "weapons",
    "pharmaceutical",
    "competitor_exposure",
    "copyright_risk",
    "counterfeit_risk",
    "child_safety_risk",
]

DISCOVERY_RESULT_LIMIT = 5
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_ROOT = SCRIPT_DIR / "data" / "brands"
DEFAULT_LOGO_LLM_PROVIDER = "ollama/qwen2.5:7b-instruct"
DEFAULT_LOGO_LLM_API_TOKEN = "no-token"

LOGO_VARIANT_LLM_SCHEMA: Dict[str, Any] = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "variant_name": {"type": "string"},
            "start_year": {"type": ["integer", "null"]},
            "end_year": {"type": ["integer", "null"]},
            "description": {"type": ["string", "null"]},
            "notes": {"type": ["string", "null"]},
            "mark_type": {"type": ["string", "null"]},
            "monochrome": {"type": ["boolean", "null"]},
            "primary_colors": {
                "type": "array",
                "items": {"type": "string"},
            },
            "has_text": {"type": ["boolean", "null"]},
            "icon_only": {"type": ["boolean", "null"]},
        },
        "required": [
            "variant_name",
            "start_year",
            "end_year",
            "description",
            "notes",
            "mark_type",
            "monochrome",
            "primary_colors",
            "has_text",
            "icon_only",
        ],
    },
}


@dataclass
class DiscoveryPlan:
    wikipedia_url: str
    logo_history_url: str
    crawl_urls: List[str]
    search_queries: List[str]
    candidate_results: List[Dict[str, Any]]
    secondary_urls: List[str]
    secondary_candidate_results: List[Dict[str, Any]]


@dataclass
class StorageLayout:
    brand_root: Path
    schema_dir: Path
    assets_dir: Path
    logo_variants_dir: Path
    support_dir: Path


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    return session


def netloc(url: str) -> str:
    return urlparse(url).netloc.lower()


def dedupe_preserve_order(values: Iterable[str]) -> List[str]:
    seen = set()
    ordered: List[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            ordered.append(value)
    return ordered


def normalize_candidate_url(url: str) -> str:
    if not url:
        return url
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlparse(url)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        uddg = parse_qs(parsed.query).get("uddg")
        if uddg:
            return unquote(uddg[0])
    return url


def file_ext_from_url(url: str, fallback: str = ".png") -> str:
    path = urlparse(url).path
    ext = Path(path).suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".svg", ".webp"}:
        return ext
    return fallback


def slugify_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    return cleaned.strip("_") or "file"


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def clean_text(value: str) -> str:
    value = re.sub(r"\[\s*\d+\s*\]", "", value)
    value = value.replace("\xa0", " ")
    value = re.sub(r"\s+", " ", value).strip()
    return value


def request_with_retries(
    session: requests.Session,
    method: str,
    url: str,
    *,
    attempts: int = 4,
    timeout: int = 30,
    backoff_seconds: float = 1.5,
    retry_statuses: Tuple[int, ...] = (429, 500, 502, 503, 504),
    **kwargs: Any,
) -> requests.Response:
    last_exc: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            response = session.request(method, url, timeout=timeout, **kwargs)
            if response.status_code in retry_statuses:
                if attempt == attempts:
                    response.raise_for_status()
                wait_seconds = backoff_seconds * (2 ** (attempt - 1))
                print(
                    f"[warn] retryable HTTP {response.status_code} for {url} "
                    f"(attempt {attempt}/{attempts}, sleep {wait_seconds:.1f}s)",
                    file=sys.stderr,
                )
                time.sleep(wait_seconds)
                continue
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_exc = exc
            if attempt == attempts:
                raise
            wait_seconds = backoff_seconds * (2 ** (attempt - 1))
            print(
                f"[warn] request failed for {url} "
                f"(attempt {attempt}/{attempts}, sleep {wait_seconds:.1f}s): {exc}",
                file=sys.stderr,
            )
            time.sleep(wait_seconds)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"request failed for {url}")


def normalize_heading_text(tag: Tag) -> str:
    return clean_text(tag.get_text(" ", strip=True))


def parse_year_range(label: str) -> Tuple[Optional[int], Optional[int]]:
    match = re.search(r"(\d{4})\s*[–-]\s*(Today|Present|\d{4})", label, flags=re.I)
    if not match:
        match = re.search(r"(\d{4})", label)
        if match:
            return int(match.group(1)), None
        return None, None
    start = int(match.group(1))
    end_raw = match.group(2)
    if end_raw.lower() in {"today", "present"}:
        return start, None
    return start, int(end_raw)


def guess_event_type(title: str) -> str:
    title_lower = title.lower()
    if "found" in title_lower or "incorporation" in title_lower:
        return "founding"
    if "profitability" in title_lower or "return" in title_lower:
        return "turnaround"
    if "decline" in title_lower or "restructuring" in title_lower:
        return "restructuring"
    if "success" in title_lower or "devices" in title_lower:
        return "growth"
    if "transition" in title_lower:
        return "transition"
    if "logo" in title_lower or "branding" in title_lower:
        return "logo_change"
    return "milestone"


def summarize_paragraphs(paragraphs: Iterable[str], limit: int = 2) -> str:
    picked = [clean_text(p) for p in paragraphs if clean_text(p)]
    return " ".join(picked[:limit]).strip()


def first_sentence(text: str) -> str:
    parts = re.split(r"(?<=[.!?])\s+", clean_text(text))
    return parts[0] if parts else clean_text(text)


def classify_secondary_page(url: str, title: str, summary: str) -> str:
    blob = f"{url} {title} {summary}".lower()
    if any(token in blob for token in ("history", "heritage", "timeline", "our story", "story")):
        return "history"
    if any(token in blob for token in ("newsroom", "press", "news", "announcement")):
        return "newsroom"
    if any(token in blob for token in ("product", "service", "offerings", "innovation", "portfolio")):
        return "products"
    if any(token in blob for token in ("about", "company", "mission", "values")):
        return "company"
    return "secondary"


def parse_secondary_page(url: str, html: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    title = clean_text(soup.title.get_text(" ", strip=True) if soup.title else "")
    paragraphs: List[str] = []
    for node in soup.select("main p, article p, p"):
        text = clean_text(node.get_text(" ", strip=True))
        if text:
            paragraphs.append(text)
        if len(paragraphs) >= 3:
            break
    headings: List[str] = []
    for node in soup.select("main h1, main h2, article h1, article h2, h1, h2"):
        text = clean_text(node.get_text(" ", strip=True))
        if text and text not in headings:
            headings.append(text)
        if len(headings) >= 6:
            break
    summary = summarize_paragraphs(paragraphs, limit=2)
    return {
        "url": url,
        "title": title or netloc(url),
        "summary": summary,
        "page_type": classify_secondary_page(url, title, summary),
        "headings": headings,
    }


def build_storage_layout(brand_id: str, data_root: Path) -> StorageLayout:
    brand_root = data_root / brand_id
    layout = StorageLayout(
        brand_root=brand_root,
        schema_dir=brand_root / "schema",
        assets_dir=brand_root / "assets",
        logo_variants_dir=brand_root / "assets" / "logo_variants",
        support_dir=brand_root / "assets" / "support",
    )
    for path in (
        layout.brand_root,
        layout.schema_dir,
        layout.assets_dir,
        layout.logo_variants_dir,
        layout.support_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)
    return layout


def extract_wikidata_like_cache(record: Dict[str, Any]) -> Dict[str, Any]:
    brand_entity = record.get("brand_entity", {})
    founding = brand_entity.get("founding", {})
    headquarters = brand_entity.get("headquarters", {})
    ownership = brand_entity.get("ownership", {})
    business_profile = brand_entity.get("business_profile", {})
    brand_identity = brand_entity.get("brand_identity", {})
    return {
        "label": brand_entity.get("canonical_name") or brand_entity.get("display_name"),
        "description": brand_entity.get("history", {}).get("brand_summary"),
        "founded": founding.get("year"),
        "founders": founding.get("founders", []),
        "headquarters": headquarters.get("location_text"),
        "country": founding.get("location_country") or headquarters.get("country"),
        "parent_company": ownership.get("parent_company"),
        "industries": business_profile.get("industries", []),
        "aliases": brand_entity.get("aliases", []),
        "official_websites": brand_identity.get("official_websites", []),
    }


def load_cached_brand_record(layout: StorageLayout) -> Optional[Dict[str, Any]]:
    for path in (
        layout.schema_dir / "brand_schema_discovery.json",
        layout.schema_dir / "brand_schema_strict.json",
    ):
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, list) and payload:
                record = payload[0]
                if record.get("matched"):
                    return record
        except Exception:
            continue
    return None


def search_web(session: requests.Session, query: str) -> List[Dict[str, Any]]:
    response = request_with_retries(
        session,
        "GET",
        "https://html.duckduckgo.com/html/",
        params={"q": query},
        timeout=20,
    )
    soup = BeautifulSoup(response.text, "html.parser")

    results: List[Dict[str, Any]] = []
    for item in soup.select(".result"):
        title_tag = item.select_one(".result__title")
        link_tag = item.select_one(".result__title a, a.result__a")
        snippet_tag = item.select_one(".result__snippet")
        if not link_tag:
            continue
        url = normalize_candidate_url(link_tag.get("href") or "")
        title = clean_text(title_tag.get_text(" ", strip=True) if title_tag else link_tag.get_text(" ", strip=True))
        snippet = clean_text(snippet_tag.get_text(" ", strip=True) if snippet_tag else "")
        if url and urlparse(url).scheme in {"http", "https"}:
            results.append(
                {
                    "query": query,
                    "url": url,
                    "title": title,
                    "snippet": snippet,
                }
            )
        if len(results) >= DISCOVERY_RESULT_LIMIT:
            break
    return results


def build_search_queries(brand_name: str) -> List[str]:
    return [
        f"{brand_name} company history founding headquarters",
        f"{brand_name} official company history about",
        f"{brand_name} logo history evolution branding",
        f"{brand_name} old new logo history",
    ]


SECOND_LEVEL_KEYWORDS: Tuple[str, ...] = (
    "about",
    "history",
    "heritage",
    "timeline",
    "story",
    "our-story",
    "company",
    "brand",
    "founder",
    "origins",
    "products",
    "services",
    "innovation",
    "newsroom",
    "press",
)

SECOND_LEVEL_EXCLUDE_KEYWORDS: Tuple[str, ...] = (
    "login",
    "signup",
    "sign-in",
    "privacy",
    "terms",
    "cookie",
    "cart",
    "checkout",
    "account",
    "support",
    "contact",
    "investor",
    "career",
)


def score_secondary_link(url: str, anchor_text: str) -> float:
    blob = f"{url} {anchor_text}".lower()
    score = 0.0
    for token in SECOND_LEVEL_KEYWORDS:
        if token in blob:
            score += 2.0
    if any(token in blob for token in ("history", "heritage", "timeline", "our-story")):
        score += 2.5
    if any(token in blob for token in SECOND_LEVEL_EXCLUDE_KEYWORDS):
        score -= 4.0
    if re.search(r"\.(pdf|jpg|jpeg|png|svg|webp|mp4|mov|pptx?)$", url.lower()):
        score += 1.0
    return score


def discover_secondary_pages(
    session: requests.Session,
    seed_url: str,
    *,
    max_results: int = 4,
) -> List[Dict[str, Any]]:
    try:
        html = get_html(session, seed_url)
    except requests.RequestException as exc:
        print(f"[warn] secondary discovery failed for {seed_url}: {exc}", file=sys.stderr)
        return []

    base_domain = netloc(seed_url)
    soup = BeautifulSoup(html, "html.parser")
    candidates: List[Dict[str, Any]] = []
    seen_urls = set()

    for link in soup.find_all("a", href=True):
        href = normalize_candidate_url(link.get("href") or "")
        if not href or href.startswith("#"):
            continue
        absolute_url = urljoin(seed_url, href)
        parsed = urlparse(absolute_url)
        if parsed.scheme not in {"http", "https"}:
            continue
        if netloc(absolute_url) != base_domain:
            continue
        if absolute_url == seed_url:
            continue
        absolute_url = absolute_url.split("#", 1)[0]
        if absolute_url in seen_urls:
            continue
        seen_urls.add(absolute_url)

        anchor_text = clean_text(link.get_text(" ", strip=True))
        score = score_secondary_link(absolute_url, anchor_text)
        if score <= 0:
            continue
        candidates.append(
            {
                "url": absolute_url,
                "anchor_text": anchor_text,
                "score": score,
                "parent_url": seed_url,
            }
        )

    candidates.sort(key=lambda item: item["score"], reverse=True)
    return candidates[: max_results * 3]


def candidate_score(candidate: Dict[str, Any], official_domains: List[str]) -> float:
    url = candidate["url"]
    domain = netloc(url)
    blob = f"{candidate.get('title', '')} {candidate.get('snippet', '')} {url}".lower()
    score = 0.0

    if "wikipedia.org" in domain:
        score += 8.0
    if "wikidata.org" in domain:
        score += 5.0
    if any(domain.endswith(d) for d in official_domains):
        score += 7.0
    if "1000logos.net" in domain:
        score += 7.0
    if "logos-world.net" in domain:
        score += 5.0
    if "britannica.com" in domain:
        score += 4.0

    for token, weight in (
        ("history", 2.0),
        ("founded", 1.5),
        ("founding", 1.5),
        ("about", 1.0),
        ("logo", 2.0),
        ("branding", 1.0),
        ("evolution", 1.0),
        ("headquarters", 1.0),
        ("official", 1.0),
    ):
        if token in blob:
            score += weight
    return score


def choose_best_candidate(
    candidates: List[Dict[str, Any]],
    *,
    required_tokens: List[str],
    preferred_domains: List[str],
    allowed_domains: Optional[List[str]] = None,
    exact_url: Optional[str] = None,
) -> Optional[str]:
    if exact_url:
        for candidate in candidates:
            if candidate["url"] == exact_url:
                return exact_url
    best_url: Optional[str] = None
    best_score = float("-inf")
    for candidate in candidates:
        domain = netloc(candidate["url"])
        if allowed_domains and not any(allowed in domain for allowed in allowed_domains):
            continue
        blob = f"{candidate.get('title', '')} {candidate.get('snippet', '')} {candidate['url']}".lower()
        if required_tokens and not any(token in blob for token in required_tokens):
            continue
        score = candidate.get("score", 0.0)
        if any(pref in domain for pref in preferred_domains):
            score += 3.0
        if score > best_score:
            best_score = score
            best_url = candidate["url"]
    return best_url


def discover_brand_sources(
    entry: Dict[str, Any],
    wikidata: Dict[str, Any],
    session: requests.Session,
) -> DiscoveryPlan:
    brand_name = entry["brand"]
    brand_slug = slugify(brand_name)
    fallback_wikipedia_url = wikipedia_url(entry.get("wikipedia_title") or brand_name.replace(" ", "_"))
    fallback_logo_url = logo_history_urls(brand_name)[0]
    official_domains = [netloc(url) for url in wikidata.get("official_websites", []) if url]

    search_queries = build_search_queries(brand_name)
    candidate_results: List[Dict[str, Any]] = [
        {
            "query": "seed:wikipedia",
            "url": fallback_wikipedia_url,
            "title": f"{brand_name} - Wikipedia",
            "snippet": "Seed candidate from configured or inferred Wikipedia page.",
        },
        {
            "query": "seed:logo_history",
            "url": fallback_logo_url,
            "title": f"{brand_name} logo history",
            "snippet": "Seed candidate from default logo history source.",
        },
    ]
    if wikidata.get("official_websites"):
        candidate_results.append(
            {
                "query": "seed:official",
                "url": wikidata["official_websites"][0],
                "title": f"{brand_name} official website",
                "snippet": "Seed candidate from Wikidata official website.",
            }
        )

    for query in search_queries:
        for item in search_web(session, query):
            scored = dict(item)
            candidate_results.append(scored)

    deduped_candidates: List[Dict[str, Any]] = []
    seen_urls = set()
    for item in candidate_results:
        if item["url"] in seen_urls:
            continue
        seen_urls.add(item["url"])
        item["score"] = candidate_score(item, official_domains)
        deduped_candidates.append(item)

    deduped_candidates.sort(key=lambda item: item.get("score", 0.0), reverse=True)

    wikipedia_url_selected = choose_best_candidate(
        deduped_candidates,
        required_tokens=["wikipedia.org/wiki/", brand_slug],
        preferred_domains=["wikipedia.org"],
        allowed_domains=["wikipedia.org"],
        exact_url=fallback_wikipedia_url,
    ) or fallback_wikipedia_url

    logo_history_url_selected = choose_best_candidate(
        deduped_candidates,
        required_tokens=["logo"],
        preferred_domains=["1000logos.net", "logos-world.net"],
        allowed_domains=["1000logos.net", "logos-world.net", "wikipedia.org"],
    ) or fallback_logo_url

    official_secondary_candidates: List[Dict[str, Any]] = []
    if wikidata.get("official_websites"):
        official_secondary_candidates = discover_secondary_pages(
            session,
            wikidata["official_websites"][0],
            max_results=4,
        )
    selected_secondary_urls = dedupe_preserve_order(
        [item["url"] for item in official_secondary_candidates[:4]]
    )

    crawl_urls = dedupe_preserve_order(
        [
            wikipedia_url_selected,
            logo_history_url_selected,
            *selected_secondary_urls,
            *[
                item["url"]
                for item in deduped_candidates[:4]
            ],
        ]
    )

    return DiscoveryPlan(
        wikipedia_url=wikipedia_url_selected,
        logo_history_url=logo_history_url_selected,
        crawl_urls=crawl_urls,
        search_queries=search_queries,
        candidate_results=deduped_candidates[:12],
        secondary_urls=selected_secondary_urls,
        secondary_candidate_results=official_secondary_candidates[:12],
    )


def wikidata_lookup(wikidata_id: str) -> Dict[str, Any]:
    query = f"""
SELECT DISTINCT
  ?itemLabel ?description ?founded ?founderLabel ?hqLabel
  ?countryLabel ?parentLabel ?industryLabel ?aliasLabel ?website
WHERE {{
  BIND(wd:{wikidata_id} AS ?item)
  OPTIONAL {{ ?item wdt:P571 ?founded }}
  OPTIONAL {{ ?item wdt:P112 ?founder }}
  OPTIONAL {{ ?item wdt:P159 ?hq }}
  OPTIONAL {{ ?item wdt:P17  ?country }}
  OPTIONAL {{ ?item wdt:P749 ?parent }}
  OPTIONAL {{ ?item wdt:P452 ?industry }}
  OPTIONAL {{ ?item wdt:P856 ?website }}
  OPTIONAL {{ ?item skos:altLabel ?aliasLabel FILTER(LANG(?aliasLabel)="en") }}
  OPTIONAL {{ ?item schema:description ?description FILTER(LANG(?description)="en") }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en" }}
}}
"""
    session = make_session()
    response = request_with_retries(
        session,
        "GET",
        WIKIDATA_SPARQL_URL,
        params={"query": query, "format": "json"},
        timeout=30,
        attempts=5,
        backoff_seconds=2.0,
    )
    bindings = response.json()["results"]["bindings"]

    result: Dict[str, Any] = {
        "label": None,
        "description": None,
        "founded": None,
        "founders": [],
        "headquarters": None,
        "country": None,
        "parent_company": None,
        "industries": [],
        "aliases": [],
        "official_websites": [],
    }
    for row in bindings:
        def value(key: str) -> Optional[str]:
            return row[key]["value"] if key in row else None

        if result["label"] is None:
            result["label"] = value("itemLabel")
        if result["description"] is None:
            result["description"] = value("description")
        if result["founded"] is None and value("founded"):
            try:
                result["founded"] = int(value("founded")[:4])
            except ValueError:
                pass
        if value("founderLabel") and value("founderLabel") not in result["founders"]:
            result["founders"].append(value("founderLabel"))
        if result["headquarters"] is None:
            result["headquarters"] = value("hqLabel")
        if result["country"] is None:
            result["country"] = value("countryLabel")
        if result["parent_company"] is None:
            result["parent_company"] = value("parentLabel")
        if value("industryLabel") and value("industryLabel") not in result["industries"]:
            result["industries"].append(value("industryLabel"))
        if value("aliasLabel") and value("aliasLabel") not in result["aliases"]:
            result["aliases"].append(value("aliasLabel"))
        if value("website") and value("website") not in result["official_websites"]:
            result["official_websites"].append(value("website"))
    return result


def wikipedia_url(title: str) -> str:
    return f"https://en.wikipedia.org/wiki/{quote(title, safe='()_')}"


def logo_history_urls(brand_name: str) -> List[str]:
    slug = slugify(brand_name).replace("_", "-")
    return [f"https://1000logos.net/{slug}-logo/"]


async def crawl_urls(urls: List[str]) -> List[Dict[str, Any]]:
    snapshots: List[Dict[str, Any]] = []
    async with AsyncWebCrawler(config=BROWSER_CFG) as crawler:
        for url in urls:
            try:
                result = await asyncio.wait_for(
                    crawler.arun(url=url, config=CRAWL_CFG),
                    timeout=20,
                )
                markdown = (result.markdown or "").strip()
                snapshots.append(
                    {
                        "url": url,
                        "success": bool(result.success),
                        "title": getattr(result, "title", None),
                        "markdown_preview": markdown[:1200],
                        "markdown_length": len(markdown),
                        "error": None if result.success else getattr(result, "error_message", None),
                    }
                )
            except Exception as exc:
                snapshots.append(
                    {
                        "url": url,
                        "success": False,
                        "title": None,
                        "markdown_preview": "",
                        "markdown_length": 0,
                        "error": str(exc),
                    }
                )
    return snapshots


def get_html(session: requests.Session, url: str) -> str:
    response = request_with_retries(session, "GET", url, timeout=30)
    return response.text


def find_heading(root: Tag, name: str, levels: Tuple[str, ...] = ("h2", "h3")) -> Optional[Tag]:
    wanted = name.strip().lower()
    for tag in root.find_all(levels):
        if normalize_heading_text(tag).lower() == wanted:
            return tag
    return None


def section_paragraphs(start_tag: Tag, stop_names: Tuple[str, ...]) -> List[str]:
    texts: List[str] = []
    for node in start_tag.find_all_next(["p", *stop_names]):
        if node is start_tag:
            continue
        if node.name in stop_names:
            break
        if node.name == "p":
            text = clean_text(node.get_text(" ", strip=True))
            if text:
                texts.append(text)
    return texts


def wikipedia_root(soup: BeautifulSoup) -> Tag:
    return soup.select_one("#mw-content-text .mw-parser-output") or soup


def parse_wikipedia_brand_page(html: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    root = wikipedia_root(soup)

    lead_paragraphs: List[str] = []
    for child in root.find_all(["p", "h2"], recursive=True):
        if child.name == "h2":
            break
        if child.name == "p":
            text = clean_text(child.get_text(" ", strip=True))
            if text:
                lead_paragraphs.append(text)

    history_events: List[Dict[str, Any]] = []
    history_heading = find_heading(root, "History", levels=("h2",))
    if history_heading is not None:
        for node in history_heading.find_all_next(["h2", "h3"]):
            if node is history_heading:
                continue
            if node.name == "h2":
                break
            if node.name == "h3":
                title = normalize_heading_text(node)
                paragraphs = section_paragraphs(node, ("h2", "h3"))
                start_year, end_year = parse_year_range(title)
                history_events.append(
                    {
                        "title": title,
                        "start_year": start_year,
                        "end_year": end_year,
                        "event_type": guess_event_type(title),
                        "summary": summarize_paragraphs(paragraphs, limit=1),
                        "paragraphs": paragraphs[:3],
                    }
                )

    products: List[Dict[str, Any]] = []
    products_heading = find_heading(root, "Products", levels=("h2",))
    if products_heading is not None:
        for node in products_heading.find_all_next(["h2", "h3"]):
            if node is products_heading:
                continue
            if node.name == "h2":
                break
            if node.name == "h3":
                title = normalize_heading_text(node)
                products.append(
                    {
                        "line_name": title,
                        "category": "services" if title.lower() == "services" else "products",
                        "line_start_year": None,
                        "sub_brands": [],
                    }
                )

    branding_paragraphs: List[str] = []
    branding_heading = find_heading(root, "Branding", levels=("h3", "h2"))
    if branding_heading is not None:
        branding_paragraphs = section_paragraphs(branding_heading, ("h2", "h3"))

    return {
        "lead_paragraphs": lead_paragraphs[:3],
        "history_events": history_events,
        "product_lines": products,
        "branding_summary": summarize_paragraphs(branding_paragraphs, limit=2),
    }


def infer_logo_variant_name(period_label: str, body_text: str) -> str:
    body_lower = body_text.lower()
    if "monochrome" in body_lower or "black icon" in body_lower or "black bitten apple" in body_lower:
        return "Monochrome bitten apple"
    if "newton" in body_lower:
        return "Newton illustration"
    if "rainbow" in body_lower:
        return "Rainbow bitten apple"
    return period_label


def infer_logo_colors(body_text: str) -> List[str]:
    body_lower = body_text.lower()
    if "monochrome" in body_lower or "black icon" in body_lower or "black bitten apple" in body_lower:
        colors: List[str] = []
        for color in ("black", "white", "silver"):
            if color in body_lower and color not in colors:
                colors.append(color)
        return colors or ["black", "white"]
    if "rainbow" in body_lower:
        return ["red", "orange", "yellow", "green", "blue", "purple"]
    colors = []
    for color in ("black", "white", "silver", "blue"):
        if color in body_lower and color not in colors:
            colors.append(color)
    return colors


def infer_mark_type(body_text: str) -> str:
    body_lower = body_text.lower()
    if "newton" in body_lower or "illustration" in body_lower or "depicting" in body_lower:
        return "illustration"
    return "symbol"


def infer_is_monochrome(body_text: str) -> bool:
    body_lower = body_text.lower()
    return any(
        token in body_lower
        for token in ("monochrome", "black icon", "black bitten apple", "white background")
    )


def coerce_year(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    match = re.search(r"\d{4}", text)
    if not match:
        return None
    try:
        return int(match.group(0))
    except ValueError:
        return None


def normalize_string_list(values: Any) -> List[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        return []
    normalized: List[str] = []
    for value in values:
        text = clean_text(str(value))
        if text and text.lower() not in {item.lower() for item in normalized}:
            normalized.append(text)
    return normalized


def normalize_mark_type(value: Any, body_text: str) -> str:
    text = clean_text(str(value or "")).lower()
    if text in {"symbol", "illustration", "wordmark", "emblem", "badge", "monogram"}:
        return text
    return infer_mark_type(body_text)


def build_logo_variant_record(
    *,
    brand_id: str,
    variant_name: str,
    start_year: Optional[int],
    end_year: Optional[int],
    body_text: str,
    notes: Optional[str] = None,
    mark_type: Optional[str] = None,
    monochrome: Optional[bool] = None,
    primary_colors: Optional[List[str]] = None,
    has_text: Optional[bool] = None,
    icon_only: Optional[bool] = None,
    confidence: float = 0.75,
    status: str = "auto_extracted",
) -> Dict[str, Any]:
    description = clean_text(body_text)
    if start_year and end_year:
        fallback_name = f"{start_year}-{end_year}"
    elif start_year and end_year is None:
        fallback_name = f"{start_year}-present"
    else:
        fallback_name = "unknown logo"
    normalized_name = clean_text(variant_name) or fallback_name
    normalized_notes = clean_text(notes or first_sentence(description))
    normalized_mark_type = normalize_mark_type(mark_type, description)
    normalized_colors = normalize_string_list(primary_colors) or infer_logo_colors(description)
    normalized_monochrome = infer_is_monochrome(description) if monochrome is None else bool(monochrome)
    normalized_has_text = False if has_text is None else bool(has_text)
    normalized_icon_only = not normalized_has_text if icon_only is None else bool(icon_only)
    shape_keywords = ["apple"] if "apple" in description.lower() else []

    variant_id = f"{brand_id}_{slugify(normalized_name)}_{start_year or 'unknown'}"
    return {
        "logo_variant_id": variant_id,
        "brand_id": brand_id,
        "variant_name": normalized_name,
        "variant_type": "official_primary",
        "period": {
            "start_year": start_year,
            "end_year": end_year,
            "is_current": end_year is None,
        },
        "visual_definition": {
            "logo_text": None,
            "mark_type": normalized_mark_type,
            "has_text": normalized_has_text,
            "icon_only": normalized_icon_only,
            "monochrome": normalized_monochrome,
            "primary_colors": normalized_colors,
            "shape_keywords": shape_keywords,
        },
        "semantics": {
            "description": description,
            "usage_contexts": ["corporate identity"],
            "notes": normalized_notes or None,
        },
        "assets": {
            "reference_logo_urls": [],
            "reference_logo_files": [],
        },
        "relations": {
            "previous_variant_id": None,
            "next_variant_id": None,
        },
        "review": {
            "status": status,
            "confidence": confidence,
        },
    }


def build_logo_timeline_events(variants: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for variant in variants:
        events.append(
            {
                "event_id": f"{variant['logo_variant_id']}_logo_change",
                "year": variant["period"]["start_year"],
                "event_type": "logo_change",
                "title": f"Logo update: {variant['variant_name']}",
                "description": variant["semantics"]["description"],
                "related_logo_variant_id": variant["logo_variant_id"],
                "source_refs": ["logo_history"],
            }
        )
    return events


def resolve_missing_logo_periods(variants: List[Dict[str, Any]]) -> None:
    start_years = [
        item["period"]["start_year"]
        for item in variants
        if item["period"]["start_year"] is not None
    ]
    distinct_years = sorted(set(start_years))
    next_year_map = {
        year: distinct_years[index + 1]
        for index, year in enumerate(distinct_years[:-1])
    }

    for variant in variants:
        period = variant["period"]
        start_year = period["start_year"]
        if start_year is None or period["end_year"] is not None:
            continue
        next_year = next_year_map.get(start_year)
        if next_year is not None:
            period["end_year"] = next_year - 1
            period["is_current"] = False

        fallback_name = (
            f"{start_year}-{period['end_year']}"
            if period["end_year"] is not None
            else f"{start_year}-present"
        )
        if not variant["variant_name"] or re.fullmatch(r"\d{4}(?:-\d{4}|-present)?", variant["variant_name"], flags=re.I):
            variant["variant_name"] = fallback_name
            variant["logo_variant_id"] = f"{variant['brand_id']}_{slugify(fallback_name)}_{start_year}"


def extract_logo_image_urls(html: str, brand_name: str) -> List[str]:
    brand_token = brand_name.lower().replace(" ", "")
    matches = re.findall(r"https://[^\"'\s,>]+?\.(?:png|jpg|jpeg|svg|webp)", html, flags=re.I)
    urls: List[str] = []
    for url in matches:
        url_lower = url.lower()
        if brand_token not in url_lower and brand_name.lower() not in url_lower:
            continue
        if re.search(r"-\d+x\d+\.(?:png|jpg|jpeg|svg|webp)$", url_lower):
            continue
        if url not in urls:
            urls.append(url)
    return urls


def assign_logo_asset_urls(
    variants: List[Dict[str, Any]],
    image_urls: List[str],
) -> Dict[str, List[str]]:
    assigned: Dict[str, List[str]] = {variant["logo_variant_id"]: [] for variant in variants}

    for url in image_urls:
        url_lower = url.lower()
        chosen_variant_id: Optional[str] = None
        for variant in variants:
            start_year = variant["period"]["start_year"]
            if start_year and str(start_year) in url_lower:
                chosen_variant_id = variant["logo_variant_id"]
                break

        if chosen_variant_id is None:
            for variant in variants:
                name = variant["variant_name"].lower()
                if "monochrome" in name and any(token in url_lower for token in ("grey", "gray", "aqua", ".jpg", "apple-logo.png")):
                    chosen_variant_id = variant["logo_variant_id"]
                    break
                if "rainbow" in name and any(token in url_lower for token in ("colors-", "1977")):
                    chosen_variant_id = variant["logo_variant_id"]
                    break
                if "newton" in name and "1976" in url_lower:
                    chosen_variant_id = variant["logo_variant_id"]
                    break

        if chosen_variant_id is not None and url not in assigned[chosen_variant_id]:
            assigned[chosen_variant_id].append(url)

    return assigned


def download_file(session: requests.Session, url: str, output_path: Path) -> None:
    response = request_with_retries(session, "GET", url, timeout=60, stream=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as handle:
        for chunk in response.iter_content(chunk_size=1024 * 64):
            if chunk:
                handle.write(chunk)


def download_logo_assets(
    session: requests.Session,
    brand_id: str,
    layout: StorageLayout,
    variants: List[Dict[str, Any]],
    logo_html: str,
) -> Dict[str, Any]:
    all_image_urls = extract_logo_image_urls(logo_html, brand_id)
    assigned_urls = assign_logo_asset_urls(variants, all_image_urls)
    downloaded_summary: Dict[str, Any] = {
        "logo_history_image_urls": all_image_urls,
        "downloaded_files": [],
    }

    for variant in variants:
        variant_id = variant["logo_variant_id"]
        variant_dir = layout.logo_variants_dir / variant_id
        variant_dir.mkdir(parents=True, exist_ok=True)

        local_files: List[str] = []
        remote_urls = assigned_urls.get(variant_id, [])
        for index, url in enumerate(remote_urls, start=1):
            filename = f"reference_{index:02d}{file_ext_from_url(url)}"
            output_path = variant_dir / filename
            try:
                download_file(session, url, output_path)
                local_files.append(str(output_path))
                downloaded_summary["downloaded_files"].append(str(output_path))
            except requests.RequestException as exc:
                print(f"[warn] asset download failed: {url} ({exc})", file=sys.stderr)

        variant["assets"]["reference_logo_urls"] = remote_urls
        variant["assets"]["reference_logo_files"] = local_files

    overview_urls = [url for url in all_image_urls if "history" in url.lower()]
    support_files: List[str] = []
    for index, url in enumerate(overview_urls, start=1):
        output_path = layout.support_dir / f"logo_history_overview_{index:02d}{file_ext_from_url(url)}"
        try:
            download_file(session, url, output_path)
            support_files.append(str(output_path))
            downloaded_summary["downloaded_files"].append(str(output_path))
        except requests.RequestException as exc:
            print(f"[warn] support asset download failed: {url} ({exc})", file=sys.stderr)

    downloaded_summary["support_files"] = support_files
    return downloaded_summary


def fetch_secondary_page_summaries(
    session: requests.Session,
    urls: List[str],
) -> List[Dict[str, Any]]:
    summaries: List[Dict[str, Any]] = []
    for url in urls:
        try:
            html = get_html(session, url)
            summaries.append(parse_secondary_page(url, html))
        except requests.RequestException as exc:
            summaries.append(
                {
                    "url": url,
                    "title": netloc(url),
                    "summary": "",
                    "page_type": "secondary",
                    "headings": [],
                    "error": str(exc),
                }
            )
    return summaries


def article_outline_text(article: Tag) -> str:
    parts: List[str] = []
    for node in article.select("h1, h2, h3, h4, p"):
        text = clean_text(node.get_text(" ", strip=True))
        if not text:
            continue
        if node.name in {"h1", "h2", "h3", "h4"}:
            parts.append(f"## {text}")
        else:
            parts.append(text)
    return "\n".join(parts)


def extract_logo_history_with_llm(
    html: str,
    *,
    brand_name: str,
    brand_id: str,
    source_url: str,
) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    article = soup.select_one("article") or soup.select_one("main") or soup.body or soup
    article_content = article_outline_text(article)

    strategy = LLMExtractionStrategy(
        llm_config=LLMConfig(
            provider=DEFAULT_LOGO_LLM_PROVIDER,
            api_token=DEFAULT_LOGO_LLM_API_TOKEN,
        ),
        schema=LOGO_VARIANT_LLM_SCHEMA,
        extraction_type="schema",
        instruction=(
            f"Extract the official historical logo variants for the brand {brand_name} from this logo-history page. "
            "Return one item per distinct historical logo period. "
            "Exclude decorative assets, favicon icons, font samples, color palette images, and duplicate renderings of the same era. "
            "Use null when a field is not stated explicitly. "
            "Keep variant_name concise and human-readable. "
            "For current logo periods that say present or today, set end_year to null. "
            "Do not invent dates or variants."
        ),
        apply_chunking=False,
        force_json_response=True,
        input_format="markdown",
        verbose=False,
    )
    extracted = strategy.run(source_url, [article_content])

    variants: List[Dict[str, Any]] = []
    for item in extracted:
        if item.get("error"):
            continue
        variant = build_logo_variant_record(
            brand_id=brand_id,
            variant_name=item.get("variant_name") or "",
            start_year=coerce_year(item.get("start_year")),
            end_year=coerce_year(item.get("end_year")),
            body_text=clean_text(str(item.get("description") or "")),
            notes=item.get("notes"),
            mark_type=item.get("mark_type"),
            monochrome=item.get("monochrome"),
            primary_colors=normalize_string_list(item.get("primary_colors")),
            has_text=item.get("has_text"),
            icon_only=item.get("icon_only"),
            confidence=0.68,
            status="llm_extracted",
        )
        if variant["period"]["start_year"] is None and not variant["semantics"]["description"]:
            continue
        variants.append(variant)

    variants.sort(
        key=lambda item: (
            item["period"]["start_year"] is None,
            item["period"]["start_year"] or 9999,
            item["variant_name"],
        )
    )
    resolve_missing_logo_periods(variants)
    for index, variant in enumerate(variants):
        if index > 0:
            variant["relations"]["previous_variant_id"] = variants[index - 1]["logo_variant_id"]
        if index + 1 < len(variants):
            variant["relations"]["next_variant_id"] = variants[index + 1]["logo_variant_id"]

    return {
        "logo_variants": variants,
        "timeline_events": build_logo_timeline_events(variants),
        "extraction_backend": "llm",
    }


def parse_logo_history_page(
    html: str,
    *,
    brand_name: str,
    brand_id: str,
    source_url: str,
    parser_mode: str = "auto",
) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    article = soup.select_one("article") or soup

    variants: List[Dict[str, Any]] = []

    if parser_mode in {"heuristic", "auto"}:
        for heading in article.select("h2, h3, h4"):
            label = normalize_heading_text(heading)
            if not re.match(r"^\d{4}\s*[–-]\s*(\d{4}|Today|Present)$", label, flags=re.I):
                continue
            paragraphs = section_paragraphs(heading, ("h2", "h3", "h4"))
            body = summarize_paragraphs(paragraphs, limit=2)
            start_year, end_year = parse_year_range(label)
            variants.append(
                build_logo_variant_record(
                    brand_id=brand_id,
                    variant_name=infer_logo_variant_name(label, body),
                    start_year=start_year,
                    end_year=end_year,
                    body_text=body,
                    confidence=0.75,
                    status="auto_extracted",
                )
            )

    variants.sort(
        key=lambda item: (
            item["period"]["start_year"] is None,
            item["period"]["start_year"] or 9999,
            item["variant_name"],
        )
    )
    resolve_missing_logo_periods(variants)
    for index, variant in enumerate(variants):
        if index > 0:
            variant["relations"]["previous_variant_id"] = variants[index - 1]["logo_variant_id"]
        if index + 1 < len(variants):
            variant["relations"]["next_variant_id"] = variants[index + 1]["logo_variant_id"]

    if variants and parser_mode != "llm":
        return {
            "logo_variants": variants,
            "timeline_events": build_logo_timeline_events(variants),
            "extraction_backend": "heuristic",
        }

    if parser_mode in {"auto", "llm"}:
        try:
            llm_result = extract_logo_history_with_llm(
                html,
                brand_name=brand_name,
                brand_id=brand_id,
                source_url=source_url,
            )
            if llm_result["logo_variants"]:
                return llm_result
        except Exception as exc:
            print(f"[warn] logo LLM extraction failed for {brand_name}: {exc}", file=sys.stderr)

    return {
        "logo_variants": variants,
        "timeline_events": build_logo_timeline_events(variants),
        "extraction_backend": "heuristic" if variants else "none",
    }


def build_timeline_events(
    brand_id: str,
    history_events: List[Dict[str, Any]],
    logo_timeline_events: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for event in history_events:
        event_id = f"{brand_id}_{slugify(event['title'])}_{event['start_year'] or 'unknown'}"
        events.append(
            {
                "event_id": event_id,
                "year": event["start_year"],
                "event_type": event["event_type"],
                "title": event["title"],
                "description": event["summary"],
                "related_logo_variant_id": None,
                "source_refs": ["wikipedia_history"],
            }
        )
    events.extend(logo_timeline_events)
    events.sort(key=lambda item: (item.get("year") is None, item.get("year") or 9999, item["title"]))
    return events


def build_brand_record(
    entry: Dict[str, Any],
    wikidata: Dict[str, Any],
    wiki_page: Dict[str, Any],
    logo_history: Dict[str, Any],
    crawled_sources: List[Dict[str, Any]],
    mode: str,
    discovery_plan: Optional[DiscoveryPlan],
    layout: StorageLayout,
    asset_summary: Dict[str, Any],
    secondary_page_summaries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    brand_name = entry["brand"]
    brand_id = slugify(brand_name)
    current_variant = next(
        (item for item in logo_history["logo_variants"] if item["period"]["is_current"]),
        None,
    )

    timeline_events = build_timeline_events(
        brand_id=brand_id,
        history_events=wiki_page["history_events"],
        logo_timeline_events=logo_history["timeline_events"],
    )

    brand_summary = summarize_paragraphs(wiki_page["lead_paragraphs"], limit=2)
    growth_story = " ".join(
        event["summary"] for event in wiki_page["history_events"][:4] if event["summary"]
    ).strip()

    source_urls = [item["url"] for item in crawled_sources if item.get("success")]
    brand_entity = {
        "brand_id": brand_id,
        "canonical_name": wikidata.get("label") or brand_name,
        "display_name": brand_name,
        "aliases": wikidata.get("aliases", []),
        "brand_status": "active",
        "entity_type": "company",
        "founding": {
            "year": wikidata.get("founded"),
            "date": None,
            "location_text": None,
            "location_country": wikidata.get("country"),
            "founders": wikidata.get("founders", []),
        },
        "headquarters": {
            "location_text": wikidata.get("headquarters"),
            "country": wikidata.get("country"),
        },
        "ownership": {
            "parent_company": wikidata.get("parent_company"),
            "subsidiaries": [],
            "sub_brands": [],
        },
        "business_profile": {
            "industries": wikidata.get("industries", []),
            "product_categories": [item["line_name"] for item in wiki_page["product_lines"]],
            "target_markets": [],
            "main_products_or_services": [item["line_name"] for item in wiki_page["product_lines"]],
        },
        "history": {
            "brand_summary": brand_summary,
            "growth_story_summary": growth_story,
            "key_milestones": [
                {
                    "year": item["year"],
                    "event_type": item["event_type"],
                    "title": item["title"],
                    "description": item["description"],
                }
                for item in timeline_events
                if item["event_type"] != "logo_change"
            ],
        },
        "brand_identity": {
            "official_colors": current_variant["visual_definition"]["primary_colors"] if current_variant else [],
            "slogans": [],
            "official_websites": wikidata.get("official_websites", []),
        },
        "commercial_relations": {
            "sponsorships": [],
            "collaborations": [],
            "sports_teams": [],
            "competitors": [],
        },
        "risk_profile": {
            "risk_tags": [],
            "sensitive_verticals": [],
            "brand_safety_notes": None,
        },
        "source_trace": {
            "wikidata_id": entry["wikidata_id"],
            "wikipedia_title": entry.get("wikipedia_title"),
            "mode": mode,
            "brand_root": str(layout.brand_root),
            "schema_dir": str(layout.schema_dir),
            "logo_variants_dir": str(layout.logo_variants_dir),
            "support_dir": str(layout.support_dir),
            "selected_wikipedia_url": discovery_plan.wikipedia_url if discovery_plan else wikipedia_url(entry.get("wikipedia_title") or brand_name.replace(" ", "_")),
            "selected_logo_history_url": discovery_plan.logo_history_url if discovery_plan else logo_history_urls(brand_name)[0],
            "logo_history_extraction_backend": logo_history.get("extraction_backend", "unknown"),
            "search_queries": discovery_plan.search_queries if discovery_plan else [],
            "candidate_results": discovery_plan.candidate_results if discovery_plan else [],
            "selected_secondary_urls": discovery_plan.secondary_urls if discovery_plan else [],
            "secondary_candidate_results": discovery_plan.secondary_candidate_results if discovery_plan else [],
            "secondary_page_summaries": secondary_page_summaries,
            "logo_history_image_urls": asset_summary.get("logo_history_image_urls", []),
            "downloaded_asset_files": asset_summary.get("downloaded_files", []),
            "support_files": asset_summary.get("support_files", []),
            "sources": crawled_sources,
            "source_urls": source_urls,
        },
        "review": {
            "status": "auto_extracted",
            "confidence": 0.8,
        },
    }

    return {
        "schema_version": "logo_schema_v1_brand_core",
        "fetch_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "query": brand_name,
        "brand_entity": brand_entity,
        "logo_variants": logo_history["logo_variants"],
        "timeline_events": timeline_events,
        "product_lines": wiki_page["product_lines"],
        "matched": True,
    }


async def fetch_brand_async(
    entry: Dict[str, Any],
    mode: str,
    data_root: Path,
    logo_parser_mode: str,
) -> Dict[str, Any]:
    brand_name = entry["brand"]
    brand_id = slugify(brand_name)
    print(f"[info] researching brand: {brand_name}", file=sys.stderr)
    layout = build_storage_layout(brand_id, data_root)
    cached_record = load_cached_brand_record(layout)

    session = make_session()
    try:
        wikidata = wikidata_lookup(entry["wikidata_id"])
    except requests.RequestException as exc:
        if cached_record:
            print(
                f"[warn] using cached brand schema as Wikidata fallback for {brand_name}: {exc}",
                file=sys.stderr,
            )
            wikidata = extract_wikidata_like_cache(cached_record)
        else:
            raise
    discovery_plan: Optional[DiscoveryPlan] = None

    if mode == "discovery":
        discovery_plan = discover_brand_sources(entry, wikidata, session)
        wiki_url = discovery_plan.wikipedia_url
        logo_url = discovery_plan.logo_history_url
        source_urls = discovery_plan.crawl_urls
    else:
        wiki_title = entry.get("wikipedia_title") or brand_name.replace(" ", "_")
        wiki_url = wikipedia_url(wiki_title)
        logo_url = (entry.get("logo_history_urls") or logo_history_urls(brand_name))[0]
        source_urls = dedupe_preserve_order([wiki_url, logo_url])

    crawled_sources = await crawl_urls(source_urls)

    wiki_html = get_html(session, wiki_url)
    logo_html = get_html(session, logo_url)

    wiki_page = parse_wikipedia_brand_page(wiki_html)
    logo_history = parse_logo_history_page(
        logo_html,
        brand_name=brand_name,
        brand_id=brand_id,
        source_url=logo_url,
        parser_mode=logo_parser_mode,
    )
    secondary_page_summaries = fetch_secondary_page_summaries(
        session,
        discovery_plan.secondary_urls if discovery_plan else [],
    )
    asset_summary = download_logo_assets(
        session=session,
        brand_id=brand_id,
        layout=layout,
        variants=logo_history["logo_variants"],
        logo_html=logo_html,
    )

    record = build_brand_record(
        entry=entry,
        wikidata=wikidata,
        wiki_page=wiki_page,
        logo_history=logo_history,
        crawled_sources=crawled_sources,
        mode=mode,
        discovery_plan=discovery_plan,
        layout=layout,
        asset_summary=asset_summary,
        secondary_page_summaries=secondary_page_summaries,
    )
    print(f"[info] ✓ {brand_name} done", file=sys.stderr)
    return record


async def run_batch(
    entries: List[Dict[str, Any]],
    mode: str,
    data_root: Path,
    logo_parser_mode: str,
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for entry in entries:
        try:
            records.append(
                await fetch_brand_async(
                    entry,
                    mode=mode,
                    data_root=data_root,
                    logo_parser_mode=logo_parser_mode,
                )
            )
        except Exception as exc:
            print(f"[error] failed for {entry.get('brand')}: {exc}", file=sys.stderr)
            records.append(
                {
                    "schema_version": "logo_schema_v1_brand_core",
                    "query": entry.get("brand"),
                    "matched": False,
                    "error": str(exc),
                }
            )
    return records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch brand schema records with Crawl4AI + Wikidata."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--brand", help="Brand name, e.g. 'Apple'")
    mode.add_argument("--batch", help="Path to batch config JSON")

    parser.add_argument("--wikidata-id", default=None, help="Wikidata entity id, e.g. Q312")
    parser.add_argument("--wikipedia-title", default=None, help="Wikipedia page title, e.g. Apple_Inc.")
    parser.add_argument(
        "--mode",
        choices=("strict", "discovery"),
        default="strict",
        help="strict: use fixed trusted sources; discovery: search and rank candidate sources first",
    )
    parser.add_argument(
        "--data-root",
        default=str(DEFAULT_DATA_ROOT),
        help="Root directory for per-brand schema and asset storage",
    )
    parser.add_argument(
        "--logo-parser",
        choices=("heuristic", "auto", "llm"),
        default="auto",
        help="heuristic: fixed parser; auto: heuristic then local LLM fallback; llm: force local LLM extraction",
    )
    parser.add_argument("--output", default="brand_schema_records.json", help="Output JSON file path")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.brand:
        if not args.wikidata_id:
            print("[error] --wikidata-id required with --brand", file=sys.stderr)
            return 1
        entries = [
            {
                "brand": args.brand,
                "wikidata_id": args.wikidata_id,
                "wikipedia_title": args.wikipedia_title,
            }
        ]
    else:
        batch_path = Path(args.batch)
        if not batch_path.exists():
            print(f"[error] batch file not found: {batch_path}", file=sys.stderr)
            return 1
        entries = json.loads(batch_path.read_text(encoding="utf-8"))

    data_root = Path(args.data_root)
    records = asyncio.run(
        run_batch(
            entries,
            mode=args.mode,
            data_root=data_root,
            logo_parser_mode=args.logo_parser,
        )
    )
    output_path = Path(args.output)
    output_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[info] wrote {len(records)} record(s) -> {output_path}", file=sys.stderr)
    print(json.dumps({"output": str(output_path), "records": len(records)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
