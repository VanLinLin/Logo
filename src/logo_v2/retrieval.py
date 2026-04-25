from __future__ import annotations

from typing import Dict, Iterable, List
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .models import ResearchQuery, UrlCandidate


LOGO_HISTORY_DOMAINS = ("1000logos.net", "logos-world.net")
SOCIAL_DOMAINS = ("twitter.com", "x.com", "facebook.com", "instagram.com", "linkedin.com", "tiktok.com")
FORUM_DOMAINS = ("reddit.com", "quora.com", "stackoverflow.com")
NEWS_HINTS = ("/news/", "newsroom", "press", "release")


def netloc(url: str) -> str:
    return urlparse(url).netloc.lower()


def is_same_or_subdomain(domain: str, candidates: Iterable[str]) -> bool:
    for candidate in candidates:
        normalized = candidate.lower().strip()
        if not normalized:
            continue
        if domain == normalized or domain.endswith(f".{normalized}"):
            return True
    return False


def classify_source_type(url: str, official_domains: List[str]) -> str:
    domain = netloc(url)
    lower_url = url.lower()
    if is_same_or_subdomain(domain, official_domains):
        if any(token in lower_url for token in ("/jobs", "/careers", "/career")):
            return "job"
        if any(token in lower_url for token in ("/shop", "/store", "/buy")):
            return "marketplace"
        return "official"
    if domain.endswith("wikipedia.org"):
        return "wikipedia"
    if domain.endswith("wikidata.org"):
        return "wikidata"
    if is_same_or_subdomain(domain, LOGO_HISTORY_DOMAINS):
        return "logo_history"
    if is_same_or_subdomain(domain, SOCIAL_DOMAINS):
        return "social"
    if is_same_or_subdomain(domain, FORUM_DOMAINS):
        return "forum"
    if any(token in lower_url for token in NEWS_HINTS):
        return "news"
    return "reference"


def trust_policy_for_source_type(source_type: str) -> str:
    if source_type in {"official", "wikipedia", "wikidata", "logo_history"}:
        return "allow"
    if source_type in {"reference", "news"}:
        return "review"
    return "block"


def search_duckduckgo(query: str, *, limit: int = 8) -> List[Dict[str, str]]:
    try:
        response = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )
        response.raise_for_status()
    except requests.RequestException:
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    results: List[Dict[str, str]] = []
    for block in soup.select(".result"):
        anchor = block.select_one("a.result__a")
        if anchor is None:
            continue
        href = anchor.get("href") or ""
        parsed = urlparse(href)
        if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
            uddg = parse_qs(parsed.query).get("uddg")
            if uddg:
                href = unquote(uddg[0])
        snippet_node = block.select_one(".result__snippet")
        results.append(
            {
                "url": href,
                "title": anchor.get_text(" ", strip=True),
                "snippet": snippet_node.get_text(" ", strip=True) if snippet_node else "",
            }
        )
        if len(results) >= limit:
            break
    return results


def search_wikipedia(query: str, *, limit: int = 5) -> List[Dict[str, str]]:
    try:
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "format": "json",
                "srsearch": query,
                "srlimit": limit,
            },
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )
        response.raise_for_status()
    except requests.RequestException:
        return []

    results: List[Dict[str, str]] = []
    for item in response.json().get("query", {}).get("search", []):
        title = item.get("title") or ""
        results.append(
            {
                "url": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
                "title": title,
                "snippet": BeautifulSoup(item.get("snippet", ""), "html.parser").get_text(" ", strip=True),
            }
        )
    return results


def normalize_tokens(value: str) -> List[str]:
    cleaned = value.replace("_", " ").replace("(", " ").replace(")", " ").replace(",", " ")
    return [token.lower() for token in cleaned.split() if token.strip()]


def title_matches_alias(alias: str, title: str, snippet: str = "") -> bool:
    alias_tokens = {token for token in normalize_tokens(alias) if len(token) >= 3}
    title_tokens = set(normalize_tokens(title))
    snippet_tokens = set(normalize_tokens(snippet))
    if not alias_tokens:
        return False
    return bool(alias_tokens & title_tokens) or bool(alias_tokens & snippet_tokens)


def discover_official_site_candidates(official_websites: List[str], *, limit: int = 12) -> List[Dict[str, str]]:
    candidates: List[Dict[str, str]] = []
    keywords = ("about", "history", "our-story", "story", "brand", "company", "mission", "who-we-are", "news", "press")
    for website in official_websites:
        try:
            response = requests.get(
                website,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=30,
            )
            response.raise_for_status()
        except requests.RequestException:
            continue

        website_domain = netloc(website)
        soup = BeautifulSoup(response.text, "html.parser")
        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href") or ""
            absolute = urljoin(website, href).split("#", 1)[0]
            if not absolute.startswith("http"):
                continue
            if not is_same_or_subdomain(netloc(absolute), [website_domain]):
                continue
            blob = f"{absolute} {anchor.get_text(' ', strip=True)}".lower()
            if not any(token in blob for token in keywords):
                continue
            candidates.append(
                {
                    "url": absolute,
                    "title": anchor.get_text(" ", strip=True) or absolute,
                    "snippet": "Discovered from official site navigation.",
                }
            )
            if len(candidates) >= limit:
                return candidates
    return candidates


def generate_alias_url_candidates(aliases: List[str]) -> List[Dict[str, str]]:
    candidates: List[Dict[str, str]] = []
    seen = set()
    for alias in aliases:
        slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in alias).strip("-")
        for template in (
            f"https://1000logos.net/{slug}-logo/",
            f"https://logos-world.net/{slug}-logo/",
        ):
            if template in seen:
                continue
            seen.add(template)
            if not url_exists(template):
                continue
            candidates.append(
                {
                    "url": template,
                    "title": f"{alias} logo history",
                    "snippet": "Generated alias candidate for logo-history sites.",
                }
            )
    return candidates


def url_exists(url: str) -> bool:
    try:
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=20,
            allow_redirects=True,
        )
        return response.status_code == 200
    except requests.RequestException:
        return False


def build_seed_candidates(
    plan: Dict[str, object],
    official_websites: List[str],
    wikipedia_title: str | None,
) -> List[UrlCandidate]:
    candidates: List[UrlCandidate] = []
    for url in official_websites:
        candidates.append(
            UrlCandidate(
                url=url,
                title="Official website",
                snippet="Seed official website from entity resolution.",
                role="official_home",
                query="seed:official",
                source_type="official",
                trust_policy="allow",
                domain=netloc(url),
                score=0.0,
                selection_reason="seed_official_website",
            )
        )
    if wikipedia_title:
        url = f"https://en.wikipedia.org/wiki/{wikipedia_title.replace(' ', '_')}"
        candidates.append(
            UrlCandidate(
                url=url,
                title="Wikipedia",
                snippet="Seed Wikipedia page from entity resolution.",
                role="wikipedia",
                query="seed:wikipedia",
                source_type="wikipedia",
                trust_policy="allow",
                domain=netloc(url),
                score=0.0,
                selection_reason="seed_wikipedia",
            )
        )
    return candidates


def retrieve_candidates(
    plan: Dict[str, object],
    official_websites: List[str],
    wikipedia_title: str | None,
) -> List[UrlCandidate]:
    queries = [
        ResearchQuery(**item)
        for item in plan.get("queries", [])
    ]
    official_domains = [netloc(url) for url in official_websites if url]
    candidate_map: Dict[str, UrlCandidate] = {}

    for candidate in build_seed_candidates(plan, official_websites, wikipedia_title):
        candidate_map[candidate.url] = candidate

    aliases = [str(item) for item in plan.get("aliases", [])]
    for item in generate_alias_url_candidates(aliases):
        source_type = classify_source_type(item["url"], official_domains)
        candidate_map[item["url"]] = UrlCandidate(
            url=item["url"],
            title=item["title"],
            snippet=item["snippet"],
            role="logo_history",
            query="generated:logo_history_alias",
            source_type=source_type,
            trust_policy=trust_policy_for_source_type(source_type),
            domain=netloc(item["url"]),
        )

    for item in discover_official_site_candidates(official_websites):
        source_type = classify_source_type(item["url"], official_domains)
        candidate_map[item["url"]] = UrlCandidate(
            url=item["url"],
            title=item["title"],
            snippet=item["snippet"],
            role="official_about",
            query="generated:official_site_navigation",
            source_type=source_type,
            trust_policy=trust_policy_for_source_type(source_type),
            domain=netloc(item["url"]),
        )

    for alias in aliases[:4]:
        for item in search_wikipedia(alias):
            if not title_matches_alias(alias, item["title"], item["snippet"]):
                continue
            source_type = classify_source_type(item["url"], official_domains)
            candidate_map[item["url"]] = UrlCandidate(
                url=item["url"],
                title=item["title"],
                snippet=item["snippet"],
                role="wikipedia",
                query=f"wikipedia:{alias}",
                source_type=source_type,
                trust_policy=trust_policy_for_source_type(source_type),
                domain=netloc(item["url"]),
            )

    for query in queries:
        for item in search_duckduckgo(query.query):
            source_type = classify_source_type(item["url"], official_domains)
            trust_policy = trust_policy_for_source_type(source_type)
            candidate = UrlCandidate(
                url=item["url"],
                title=item["title"],
                snippet=item["snippet"],
                role=query.role,
                query=query.query,
                source_type=source_type,
                trust_policy=trust_policy,
                domain=netloc(item["url"]),
            )
            existing = candidate_map.get(candidate.url)
            if existing is None:
                candidate_map[candidate.url] = candidate
            elif existing.role != candidate.role and existing.query.startswith("seed:"):
                continue
            elif len(candidate.query) < len(existing.query):
                candidate_map[candidate.url] = candidate

    return list(candidate_map.values())
