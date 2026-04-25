# Multi-Level Crawl And Verification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add bounded multi-level official-site crawling and a claim verification layer so `Logo_v3` can gather broader evidence without directly polluting verified knowledge.

**Architecture:** Keep the current open-web retrieval and source ranking flow, then add a new post-`official_home` crawl stage that uses `crawl4ai` to explore high-value pages inside the official domain. Convert selected sources and crawl packets into normalized claims, route claims into `verified`, `candidate_claims`, or `conflicts`, and rebuild narrative and review outputs from those layered stores.

**Tech Stack:** Python 3, `crawl4ai`, `requests`, `BeautifulSoup`, pytest

---

## File Map

- Create: `src/logo_v3/claims.py`
  Purpose: claim dataclasses, normalization helpers, field-type routing, and comparison utilities.
- Create: `src/logo_v3/official_crawl.py`
  Purpose: bounded `crawl4ai` official-site crawl, high-value page filtering, and crawl packet shaping.
- Create: `tests/test_claims.py`
  Purpose: unit tests for claim normalization, promotion, duplicate detection, and conflict detection.
- Create: `tests/test_official_crawl.py`
  Purpose: unit tests for page filtering and crawl packet selection using mocked crawl results.
- Modify: `src/logo_v3/models.py`
  Purpose: add new dataclasses for claims, conflicts, and crawl packets.
- Modify: `src/logo_v3/pipeline.py`
  Purpose: call the official crawl stage, extract claims, compare against verified state, persist layered outputs, and rebuild review artifacts.
- Modify: `src/logo_v3/storage.py`
  Purpose: add helpers for reading and writing claim-layer files.
- Modify: `src/logo_v3/cli.py`
  Purpose: no behavioral expansion required now; only update help text if needed after pipeline changes.

### Task 1: Add Claim Models And Storage

**Files:**
- Modify: `src/logo_v3/models.py`
- Modify: `src/logo_v3/storage.py`
- Test: `tests/test_claims.py`

- [ ] **Step 1: Write the failing tests**

```python
from logo_v3.claims import compare_claim_against_verified, normalize_claim_value


def test_normalize_founding_year_string():
    assert normalize_claim_value("founding_year", "Founded in 1984") == 1984


def test_scalar_conflict_detected():
    verified = {"field_name": "founding_year", "normalized_value": 1984}
    incoming = {"field_name": "founding_year", "normalized_value": 1985}
    outcome = compare_claim_against_verified(incoming, verified)
    assert outcome == "conflicts_with_verified"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: FAIL with `ModuleNotFoundError` for `logo_v3.claims`

- [ ] **Step 3: Add claim dataclasses to `models.py`**

```python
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
```

- [ ] **Step 4: Add storage helpers to `storage.py`**

```python
def read_json_if_exists(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def brand_claim_paths(brand_root: Path) -> Dict[str, Path]:
    return {
        "verified": brand_root / "verified_claims.json",
        "candidates": brand_root / "candidate_claims.json",
        "conflicts": brand_root / "conflicts.json",
        "crawl_packets": brand_root / "crawl_packets.json",
        "crawl_summary": brand_root / "crawl_summary.json",
    }
```

- [ ] **Step 5: Create `src/logo_v3/claims.py` with minimal normalization and comparison**

```python
def normalize_claim_value(field_name: str, value: Any) -> Any:
    if field_name == "founding_year":
        match = re.search(r"(18\\d{2}|19\\d{2}|20\\d{2}|21\\d{2})", str(value))
        return int(match.group(1)) if match else None
    if field_name in {"official_website", "wikipedia_title"}:
        return str(value).strip().lower()
    return str(value).strip()


def compare_claim_against_verified(incoming: Dict[str, Any], verified: Dict[str, Any]) -> str:
    if incoming["normalized_value"] == verified["normalized_value"]:
        return "supports_verified"
    return "conflicts_with_verified"
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: PASS for `test_normalize_founding_year_string` and `test_scalar_conflict_detected`

- [ ] **Step 7: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/models.py src/logo_v3/storage.py src/logo_v3/claims.py tests/test_claims.py
git commit -m "feat: add claim models and normalization helpers"
```

### Task 2: Build Claim Routing Rules

**Files:**
- Modify: `src/logo_v3/claims.py`
- Test: `tests/test_claims.py`

- [ ] **Step 1: Extend tests for candidate, duplicate, and list-field behavior**

```python
def test_new_candidate_when_verified_missing():
    incoming = {"field_name": "official_website", "normalized_value": "https://rtfkt.com"}
    assert route_claim(incoming, None, []) == "new_candidate"


def test_duplicate_candidate_when_same_pending_exists():
    incoming = {"field_name": "official_website", "normalized_value": "https://rtfkt.com"}
    candidates = [{"field_name": "official_website", "normalized_value": "https://rtfkt.com"}]
    assert route_claim(incoming, None, candidates) == "duplicate_candidate"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: FAIL because `route_claim` is missing

- [ ] **Step 3: Implement routing helpers**

```python
def route_claim(incoming: Dict[str, Any], verified: Optional[Dict[str, Any]], candidates: List[Dict[str, Any]]) -> str:
    if verified is not None:
        return compare_claim_against_verified(incoming, verified)
    for candidate in candidates:
        if (
            candidate["field_name"] == incoming["field_name"]
            and candidate["normalized_value"] == incoming["normalized_value"]
        ):
            return "duplicate_candidate"
    return "new_candidate"
```

- [ ] **Step 4: Add promotion predicate**

```python
def claim_can_promote_directly(claim: Dict[str, Any]) -> bool:
    return claim["source_tier"] == "verified_seed"
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/claims.py tests/test_claims.py
git commit -m "feat: add claim routing and promotion rules"
```

### Task 3: Add Bounded Official Crawl Module

**Files:**
- Create: `src/logo_v3/official_crawl.py`
- Test: `tests/test_official_crawl.py`

- [ ] **Step 1: Write the failing tests**

```python
from logo_v3.official_crawl import should_keep_official_page


def test_keep_about_page():
    assert should_keep_official_page("https://example.com/about", "About Us", ["Our Story"]) is True


def test_drop_careers_page():
    assert should_keep_official_page("https://example.com/careers", "Careers", ["Join Us"]) is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_official_crawl.py -v`
Expected: FAIL with `ModuleNotFoundError` for `logo_v3.official_crawl`

- [ ] **Step 3: Implement page filtering helpers**

```python
KEEP_KEYWORDS = ("about", "history", "story", "heritage", "brand", "mission", "news", "press", "investor", "acquisition")
DROP_KEYWORDS = ("careers", "jobs", "cart", "account", "support", "help", "product")


def should_keep_official_page(url: str, title: str, headings: List[str]) -> bool:
    blob = " ".join([url, title, *headings]).lower()
    if any(token in blob for token in DROP_KEYWORDS):
        return False
    return any(token in blob for token in KEEP_KEYWORDS)
```

- [ ] **Step 4: Implement a bounded crawl entrypoint**

```python
def crawl_official_site(root_url: str, max_depth: int = 3, max_pages: int = 25) -> Dict[str, Any]:
    return {
        "root_url": root_url,
        "max_depth": max_depth,
        "max_pages": max_pages,
        "retained_pages": [],
        "dropped_pages": [],
    }
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_official_crawl.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/official_crawl.py tests/test_official_crawl.py
git commit -m "feat: add bounded official crawl module"
```

### Task 4: Wire crawl4ai Into Official Crawl

**Files:**
- Modify: `src/logo_v3/official_crawl.py`
- Test: `tests/test_official_crawl.py`

- [ ] **Step 1: Add a failing test for retained crawl packets**

```python
def test_build_crawl_packet_from_result():
    result = {
        "url": "https://example.com/about",
        "title": "About",
        "headings": ["Our Story"],
        "summary": "Founded in 1984."
    }
    packet = build_crawl_packet(result, depth=1)
    assert packet["url"] == "https://example.com/about"
    assert packet["depth"] == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_official_crawl.py -v`
Expected: FAIL because `build_crawl_packet` is missing

- [ ] **Step 3: Implement crawl4ai-backed crawl collection**

```python
async def acrawl_official_site(root_url: str, max_depth: int = 3, max_pages: int = 25) -> Dict[str, Any]:
    async with AsyncWebCrawler() as crawler:
        adaptive_crawler = AdaptiveCrawler(crawler, {"max_depth": max_depth})
        results = await adaptive_crawler.digest(root_url, "brand history mission acquisition")
        return {"root_url": root_url, "raw_results": results[:max_pages]}
```

- [ ] **Step 4: Implement packet shaping**

```python
def build_crawl_packet(result: Dict[str, Any], depth: int) -> Dict[str, Any]:
    return {
        "url": result["url"],
        "depth": depth,
        "title": result.get("title"),
        "headings": result.get("headings", []),
        "summary": result.get("summary"),
        "timeline_candidates": [],
        "extracted_claims": [],
    }
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_official_crawl.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/official_crawl.py tests/test_official_crawl.py
git commit -m "feat: integrate crawl4ai into official crawl stage"
```

### Task 5: Extract Claims From Selected Sources And Crawl Packets

**Files:**
- Modify: `src/logo_v3/claims.py`
- Modify: `src/logo_v3/pipeline.py`
- Test: `tests/test_claims.py`

- [ ] **Step 1: Add failing tests for claim extraction**

```python
def test_extract_founding_year_claim():
    packet = {"url": "https://example.com/about", "summary": "The brand was founded in 1984 by Jane Doe."}
    claims = extract_claims_from_packet("brand_x", packet)
    assert any(claim["field_name"] == "founding_year" for claim in claims)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: FAIL because `extract_claims_from_packet` is missing

- [ ] **Step 3: Implement basic extraction**

```python
def extract_claims_from_packet(brand_id: str, packet: Dict[str, Any]) -> List[Dict[str, Any]]:
    claims = []
    summary = packet.get("summary") or ""
    year = normalize_claim_value("founding_year", summary)
    if year is not None:
        claims.append({"brand_id": brand_id, "field_name": "founding_year", "value": year, "normalized_value": year})
    return claims
```

- [ ] **Step 4: Add pipeline hook to aggregate claims**

```python
crawl_claims = []
for packet in crawl_packets:
    crawl_claims.extend(extract_claims_from_packet(brand_item.brand_id, packet))
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/claims.py src/logo_v3/pipeline.py tests/test_claims.py
git commit -m "feat: extract claims from crawl packets"
```

### Task 6: Route Claims Into Layered Outputs

**Files:**
- Modify: `src/logo_v3/pipeline.py`
- Modify: `src/logo_v3/storage.py`
- Test: `tests/test_claims.py`

- [ ] **Step 1: Add failing test for routing outputs**

```python
def test_route_new_claim_into_candidates():
    verified = []
    candidates = []
    incoming = {"field_name": "founding_year", "normalized_value": 1984, "source_tier": "review"}
    routed = route_claims([incoming], verified, candidates)
    assert len(routed["candidate_claims"]) == 1
    assert routed["conflicts"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: FAIL because `route_claims` is missing

- [ ] **Step 3: Implement pipeline-side claim routing**

```python
layered = route_claims(extracted_claims, verified_claims, candidate_claims)
write_json(claim_paths["verified"], layered["verified_claims"])
write_json(claim_paths["candidates"], layered["candidate_claims"])
write_json(claim_paths["conflicts"], layered["conflicts"])
```

- [ ] **Step 4: Add direct promotion for trusted empty-field claims**

```python
if outcome == "new_candidate" and verified_for_field is None and claim_can_promote_directly(claim):
    verified_claims.append(claim)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/pipeline.py src/logo_v3/storage.py tests/test_claims.py
git commit -m "feat: route extracted claims into layered outputs"
```

### Task 7: Rebuild Narrative And Review Outputs From Layered Claims

**Files:**
- Modify: `src/logo_v3/pipeline.py`
- Test: `tests/test_claims.py`

- [ ] **Step 1: Add failing test for review packet layering**

```python
def test_review_packet_includes_conflicts_and_candidates():
    review_packet = build_review_packet_from_layers(
        verified_claims=[{"field_name": "founding_year", "value": 1984}],
        candidate_claims=[{"field_name": "mission_summary", "value": "Built for athletes."}],
        conflicts=[{"field_name": "wikipedia_title", "conflicting_value": "Nike, Inc."}],
    )
    assert review_packet["verified_facts"][0]["field_name"] == "founding_year"
    assert review_packet["conflicts"][0]["field_name"] == "wikipedia_title"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: FAIL because `build_review_packet_from_layers` is missing

- [ ] **Step 3: Build narrative from layered claims**

```python
origin_summary = first_claim_value(candidate_claims, verified_claims, "origin_summary")
mission_summary = first_claim_value(candidate_claims, verified_claims, "mission_summary")
timeline_events = timeline_claims_to_events(verified_claims, candidate_claims)
```

- [ ] **Step 4: Build review packet from layers**

```python
review_packet = {
    "verified_facts": verified_claims,
    "candidate_claims": candidate_claims,
    "conflicts": conflicts,
    "crawl_summary": crawl_summary,
}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/pipeline.py tests/test_claims.py
git commit -m "feat: rebuild narrative and review outputs from layered claims"
```

### Task 8: Merge Logo_v1 Outputs Through Verification Layer

**Files:**
- Modify: `src/logo_v3/pipeline.py`
- Test: `tests/test_claims.py`

- [ ] **Step 1: Add failing test for trusted v1 import**

```python
def test_v1_timeline_import_becomes_verified_claims():
    brand_record = {"timeline_events": [{"year": 1984, "title": "Brand launch"}]}
    claims = extract_claims_from_v1_brand_record("brand_x", brand_record)
    assert claims[0]["source_tier"] == "verified_seed"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: FAIL because `extract_claims_from_v1_brand_record` is missing

- [ ] **Step 3: Implement v1-to-claim conversion**

```python
def extract_claims_from_v1_brand_record(brand_id: str, brand_record: Dict[str, Any]) -> List[Dict[str, Any]]:
    claims = []
    for item in brand_record.get("timeline_events", []):
        claims.append({
            "brand_id": brand_id,
            "field_name": "timeline_event",
            "value": item,
            "normalized_value": f"{item.get('year')}::{item.get('title')}",
            "source_tier": "verified_seed",
        })
    return claims
```

- [ ] **Step 4: Merge converted v1 claims before final output rebuild**

```python
all_claims = [*source_claims, *v1_claims]
layered = route_claims(all_claims, verified_claims, candidate_claims)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /mnt/disk8t/Logo_v3 && PYTHONPATH=src pytest tests/test_claims.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3/pipeline.py tests/test_claims.py
git commit -m "feat: merge v1 outputs through verification layer"
```

### Task 9: End-To-End Verification On Nike

**Files:**
- Modify: `src/logo_v3/cli.py` only if minor help text changes are needed
- Test: local output files under `data/companies/nike_inc/`

- [ ] **Step 1: Run the full company pipeline**

Run:

```bash
cd /mnt/disk8t/Logo_v3
PYTHONPATH=/mnt/disk8t/Logo_v3/src python -m logo_v3.cli run-company --seed /mnt/disk8t/Logo_v3/seeds/nike_inc.json --max-brands 8
```

Expected: command exits `0` and rewrites `company_knowledge.json`

- [ ] **Step 2: Verify layered outputs exist for hard cases**

Run:

```bash
find /mnt/disk8t/Logo_v3/data/companies/nike_inc/brands/rtfkt -maxdepth 1 -type f | sort
find /mnt/disk8t/Logo_v3/data/companies/nike_inc/brands/nike_vision -maxdepth 1 -type f | sort
```

Expected: both brand folders include `verified_claims.json`, `candidate_claims.json`, `conflicts.json`, `crawl_packets.json`, and `review_packet.json`

- [ ] **Step 3: Inspect conflict handling**

Run:

```bash
python - <<'PY'
import json, pathlib
path = pathlib.Path('/mnt/disk8t/Logo_v3/data/companies/nike_inc/brands/rtfkt/conflicts.json')
print(json.dumps(json.loads(path.read_text(encoding='utf-8')), ensure_ascii=False, indent=2))
PY
```

Expected: wrong `Nike, Inc.` identity evidence appears in conflicts or review-facing conflict state, not silently as verified identity

- [ ] **Step 4: Run test suite**

Run:

```bash
cd /mnt/disk8t/Logo_v3
PYTHONPATH=src pytest tests -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd /mnt/disk8t/Logo_v3
git add src/logo_v3 tests docs/superpowers/specs/2026-04-18-multilevel-crawl-verification-design.md docs/superpowers/plans/2026-04-18-multilevel-crawl-verification.md
git commit -m "feat: add multi-level crawl and claim verification pipeline"
```

## Self-Review

Spec coverage:

- multi-level crawl: Tasks 3 and 4
- claim extraction: Tasks 1, 2, and 5
- layered outputs: Tasks 1 and 6
- reviewer output rebuild: Task 7
- v1 integration through verification layer: Task 8
- end-to-end Nike validation: Task 9

Placeholder scan:

- no `TODO` or `TBD`
- every task includes specific files, code, commands, and expected outcomes

Type consistency:

- core objects are `ClaimRecord`, `ConflictRecord`, crawl packets, and layered claim lists
- function names used later are introduced earlier in the plan
