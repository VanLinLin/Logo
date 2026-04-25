from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .runtime import logo_python, repo_root


CRAWL4AI_TIMEOUT_SECONDS = 8
CRAWL4AI_SUBPROCESS_GRACE_SECONDS = 4
KEEP_KEYWORDS = (
    "about",
    "history",
    "our-story",
    "story",
    "heritage",
    "brand",
    "mission",
    "press",
    "investor",
    "acquisition",
    "company",
)
DROP_KEYWORDS = (
    "careers",
    "jobs",
    "cart",
    "account",
    "support",
    "help",
    "login",
    "signin",
    "privacy",
    "terms",
    "product",
    "shop",
    "store",
    "blog",
    "blogs",
    "collection",
    "collections",
    "campaign",
    "campaigns",
)


def should_keep_official_page(url: str, title: str, headings: List[str]) -> bool:
    blob = " ".join([url, title, *headings]).lower()
    if any(token in blob for token in DROP_KEYWORDS):
        return False
    return any(token in blob for token in KEEP_KEYWORDS)


def crawl_official_site(root_url: str, max_depth: int = 3, max_pages: int = 25) -> Dict[str, Any]:
    root_domain = _netloc(root_url)
    queue = deque([(root_url, 0)])
    seen: Set[str] = set()
    fetched_count = 0
    max_fetches = max(max_pages * 2, max_pages)
    retained_pages: List[Dict[str, Any]] = []
    dropped_pages: List[Dict[str, Any]] = []
    backend_notes: List[str] = []

    while queue and len(retained_pages) < max_pages and fetched_count < max_fetches:
        url, depth = queue.popleft()
        normalized_url = _strip_fragment(url)
        if normalized_url in seen or depth > max_depth:
            continue
        seen.add(normalized_url)
        if _netloc(normalized_url) != root_domain:
            continue

        page = _fetch_page(normalized_url)
        fetched_count += 1
        if page is None:
            dropped_pages.append({"url": normalized_url, "depth": depth, "reason": "fetch_failed"})
            continue
        backend_notes.extend(page.get("backend_notes") or [page.get("backend", "unknown")])

        keep = depth == 0 or should_keep_official_page(normalized_url, page["title"], page["headings"])
        if keep:
            retained_pages.append(build_crawl_packet(page, depth=depth))
        else:
            dropped_pages.append({"url": normalized_url, "depth": depth, "reason": "low_value_page"})

        if depth >= max_depth:
            continue
        for link in page.get("links", []):
            if len(seen) + len(queue) > max_pages * 3:
                break
            if _netloc(link) == root_domain and _path_is_promising(link):
                queue.append((link, depth + 1))

    return {
        "root_url": root_url,
        "max_depth": max_depth,
        "max_pages": max_pages,
        "max_fetches": max_fetches,
        "fetched_count": fetched_count,
        "retained_pages": retained_pages[:max_pages],
        "dropped_pages": dropped_pages,
        "backend": "crawl4ai_or_requests",
        "backend_notes": sorted(set(backend_notes)),
        "retained_count": len(retained_pages[:max_pages]),
        "dropped_count": len(dropped_pages),
    }


async def acrawl_official_site(root_url: str, max_depth: int = 3, max_pages: int = 25) -> Dict[str, Any]:
    return await asyncio.to_thread(crawl_official_site, root_url, max_depth, max_pages)


def build_crawl_packet(result: Dict[str, Any], depth: int) -> Dict[str, Any]:
    return {
        "url": result["url"],
        "depth": depth,
        "title": result.get("title"),
        "headings": result.get("headings", []),
        "summary": result.get("summary"),
        "paragraphs": result.get("paragraphs", []),
        "source_type": "official",
        "source_tier": "official",
        "timeline_candidates": result.get("timeline_candidates", []),
        "extracted_claims": result.get("extracted_claims", []),
    }


def _fetch_page(url: str) -> Optional[Dict[str, Any]]:
    crawl4ai_page, crawl4ai_notes = _fetch_page_with_crawl4ai(url)
    if crawl4ai_page is not None:
        return crawl4ai_page
    requests_page = _fetch_page_with_requests(url)
    if requests_page is not None:
        requests_page["backend_notes"] = [*crawl4ai_notes, "requests_fallback_success"]
    return requests_page


def _fetch_page_with_crawl4ai(url: str) -> tuple[Optional[Dict[str, Any]], List[str]]:
    try:
        from crawl4ai import AsyncWebCrawler  # type: ignore
    except Exception as exc:
        subprocess_page, subprocess_notes = _fetch_page_with_crawl4ai_subprocess(url)
        return subprocess_page, [f"crawl4ai_import_failed:{type(exc).__name__}", *subprocess_notes]

    async def _run() -> Optional[Dict[str, Any]]:
        try:
            async with AsyncWebCrawler() as crawler:
                result = await asyncio.wait_for(crawler.arun(url=url), timeout=CRAWL4AI_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise
        except Exception:
            return None
        html = getattr(result, "html", None) or getattr(result, "cleaned_html", None)
        if not html:
            markdown = getattr(result, "markdown", None)
            if markdown:
                return {
                    "url": url,
                    "title": getattr(result, "title", None) or url,
                    "headings": [],
                    "summary": str(markdown)[:1200],
                    "paragraphs": [str(markdown)[:1200]],
                    "links": [],
                    "backend": "crawl4ai_markdown",
                    "backend_notes": ["crawl4ai_success_markdown"],
                }
            return None
        page = _parse_html_page(url, html)
        page["backend"] = "crawl4ai"
        page["backend_notes"] = ["crawl4ai_success_html"]
        return page

    try:
        page = asyncio.run(_run())
        return page, ["crawl4ai_success"] if page is not None else ["crawl4ai_returned_empty"]
    except asyncio.TimeoutError:
        return None, [f"crawl4ai_timeout:{CRAWL4AI_TIMEOUT_SECONDS}s"]
    except RuntimeError as exc:
        return None, [f"crawl4ai_runtime_error:{type(exc).__name__}"]


def _fetch_page_with_crawl4ai_subprocess(url: str) -> tuple[Optional[Dict[str, Any]], List[str]]:
    python_path = logo_python()
    if not python_path.exists():
        return None, ["crawl4ai_subprocess_unavailable"]

    output_path = Path(tempfile.mkstemp(prefix="logo_v3_crawl4ai_", suffix=".json")[1])
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{repo_root() / 'src'}:{repo_root() / 'crawl4ai'}:{env.get('PYTHONPATH', '')}"
    command = [
        str(python_path),
        "-m",
        "logo_v3.crawl4ai_fetch_page",
        "--url",
        url,
        "--output",
        str(output_path),
        "--timeout",
        str(CRAWL4AI_TIMEOUT_SECONDS),
    ]
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=CRAWL4AI_TIMEOUT_SECONDS + CRAWL4AI_SUBPROCESS_GRACE_SECONDS,
            env=env,
        )
    except subprocess.TimeoutExpired:
        output_path.unlink(missing_ok=True)
        return None, [f"crawl4ai_subprocess_timeout:{CRAWL4AI_TIMEOUT_SECONDS}s"]

    notes = [f"crawl4ai_subprocess_returncode:{proc.returncode}"]
    if proc.returncode != 0:
        output_path.unlink(missing_ok=True)
        stderr_tail = (proc.stderr or "").strip().splitlines()[-1:] or ["unknown_error"]
        return None, [*notes, f"crawl4ai_subprocess_failed:{stderr_tail[0][:160]}"]

    try:
        payload = json.loads(output_path.read_text(encoding="utf-8"))
    except Exception as exc:
        output_path.unlink(missing_ok=True)
        return None, [*notes, f"crawl4ai_subprocess_bad_json:{type(exc).__name__}"]
    finally:
        output_path.unlink(missing_ok=True)

    if not payload.get("ok"):
        return None, [*notes, f"crawl4ai_subprocess_error:{payload.get('error', 'unknown')[:160]}"]

    html = payload.get("html")
    if html:
        page = _parse_html_page(url, html)
        page["backend"] = "crawl4ai_subprocess"
        page["backend_notes"] = [*notes, "crawl4ai_subprocess_success_html"]
        return page, page["backend_notes"]

    markdown = payload.get("markdown")
    if markdown:
        return (
            {
                "url": url,
                "title": payload.get("title") or url,
                "headings": [],
                "summary": str(markdown)[:1200],
                "paragraphs": [str(markdown)[:1200]],
                "links": [],
                "backend": "crawl4ai_subprocess_markdown",
                "backend_notes": [*notes, "crawl4ai_subprocess_success_markdown"],
            },
            [*notes, "crawl4ai_subprocess_success_markdown"],
        )
    return None, [*notes, "crawl4ai_subprocess_empty"]


def _fetch_page_with_requests(url: str) -> Optional[Dict[str, Any]]:
    try:
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        response.raise_for_status()
    except requests.RequestException:
        return None
    page = _parse_html_page(url, response.text)
    page["backend"] = "requests"
    return page


def _parse_html_page(url: str, html: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    title = " ".join((soup.title.get_text(" ", strip=True) if soup.title else url).split())
    headings = []
    for node in soup.select("main h1, main h2, main h3, article h1, article h2, article h3, h1, h2, h3"):
        text = " ".join(node.get_text(" ", strip=True).split())
        if text and text not in headings:
            headings.append(text)
        if len(headings) >= 8:
            break
    paragraphs = []
    for node in soup.select("main p, article p, section p, p"):
        text = " ".join(node.get_text(" ", strip=True).split())
        if len(text) < 50 or text in paragraphs:
            continue
        paragraphs.append(text)
        if len(paragraphs) >= 8:
            break
    links = []
    for anchor in soup.find_all("a", href=True):
        absolute = _strip_fragment(urljoin(url, anchor["href"]))
        if absolute.startswith("http") and absolute not in links:
            links.append(absolute)
    return {
        "url": url,
        "title": title,
        "headings": headings,
        "summary": " ".join(paragraphs[:3])[:1200] if paragraphs else None,
        "paragraphs": paragraphs,
        "links": links,
        "timeline_candidates": _extract_timeline_candidates(url, headings, paragraphs),
    }


def _extract_timeline_candidates(url: str, headings: List[str], paragraphs: List[str]) -> List[Dict[str, Any]]:
    import re

    candidates: List[Dict[str, Any]] = []
    for index, text in enumerate([*headings, *paragraphs]):
        match = re.search(r"\b(18\d{2}|19\d{2}|20\d{2}|21\d{2})\b", text)
        if not match:
            continue
        year = int(match.group(1))
        candidates.append(
            {
                "year": year,
                "title": text[:120],
                "description": text[:500],
                "event_type": _classify_event_type(text),
                "source_url": url,
                "source_kind": "official_crawl",
                "sort_key": year * 100 + index,
            }
        )
    candidates.sort(key=lambda item: (item["year"], item["sort_key"], item["title"].lower()))
    return candidates


def _classify_event_type(text: str) -> str:
    lowered = text.lower()
    if "logo" in lowered or "branding" in lowered or "identity" in lowered:
        return "logo_change"
    if "acquir" in lowered:
        return "acquisition"
    if "found" in lowered or "launch" in lowered or "introduced" in lowered:
        return "brand_milestone"
    return "historical_note"


def _path_is_promising(url: str) -> bool:
    lowered = url.lower()
    if any(token in lowered for token in DROP_KEYWORDS):
        return False
    return any(token in lowered for token in KEEP_KEYWORDS)


def _strip_fragment(url: str) -> str:
    parsed = urlparse(url)
    return parsed._replace(fragment="", query="").geturl().rstrip("/")


def _netloc(url: str) -> str:
    return urlparse(url).netloc.lower()
