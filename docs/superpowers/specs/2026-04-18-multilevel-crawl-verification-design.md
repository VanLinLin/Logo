# Multi-Level Crawl And Verification Design

## Goal

Upgrade `Logo_v3` from a mostly shallow source-selection pipeline into a broader but safer knowledge-ingestion pipeline.

The new design should:

- crawl richer official-site content, including second-level and deeper pages
- admit lower-trust or exploratory sources without letting them directly pollute the final knowledge base
- compare new claims against existing verified knowledge before promotion
- preserve conflicts and missing coverage for human review

The design target is not "crawl everything." It is "crawl widely enough to improve coverage, while isolating risk in a verification layer."

## Scope

This design covers one implementation slice:

1. multi-level crawling of official sites after `official_home` is identified
2. claim extraction from crawled pages and selected sources
3. storage for `verified`, `candidate_claims`, and `conflicts`
4. claim comparison and promotion rules
5. reviewer-facing outputs for unresolved or conflicting content

This slice does not attempt to solve:

- full autonomous open-web search
- vector retrieval or semantic database indexing
- image/logo vision verification redesign
- complete replacement of the mature `Logo_v1` deep fetcher

## Current State

The current `Logo_v3` pipeline does this:

1. discover brands from company seeds and Wikidata
2. resolve a brand entity
3. retrieve candidate URLs from seeds, search, and shallow official-site navigation
4. score and select source roles such as `official_home`, `official_about`, `wikipedia`, and `logo_history`
5. collect shallow source packets
6. run `Logo_v1` deep fetch only when a reliable `wikipedia_title` and `logo_history` source both exist
7. produce `brand_profile`, `brand_narrative`, `evidence`, and `review_packet`

This works, but it still has two structural limits:

- multi-level official-site discovery is weak and inconsistent
- newly discovered facts do not yet go through a field-level comparison layer before affecting outputs

## Design Summary

The upgraded pipeline introduces three knowledge layers:

- `verified`: trusted facts safe to serve as the current best answer
- `candidate_claims`: newly extracted facts that are useful but not yet adopted
- `conflicts`: claims that disagree with `verified` and require resolution

The pipeline also introduces a bounded official-site crawl stage:

- once `official_home` is selected, run a focused multi-level crawl inside the official domain
- use page-type and keyword guidance to prioritize high-value pages
- extract structured claims from those pages
- compare those claims against `verified`

This makes the system less conservative about discovery, but still conservative about promotion.

## Architecture

### 1. Retrieval Layer

This remains responsible for open-web candidate gathering.

Responsibilities:

- gather seeds from entity resolution
- search Wikipedia and web search providers
- discover shallow official links
- identify source roles and trust policies

Output:

- ranked URL candidates
- selected source roles

### 2. Official Multi-Level Crawl Layer

This new layer starts after `official_home` is chosen.

Responsibilities:

- crawl the official domain to bounded depth
- prioritize pages likely to contain history, purpose, acquisition, or brand context
- skip low-value areas such as account, cart, careers, generic product listing, or support pages
- collect crawl packets for each retained page

Expected crawl controls:

- domain must match the selected official domain
- maximum depth: default 3
- maximum retained pages per brand: default 25
- stop early if high-value coverage is already reached

Preferred page signals:

- URL keywords: `about`, `history`, `our-story`, `story`, `heritage`, `brand`, `company`, `mission`, `news`, `press`, `investor`, `acquisition`
- heading keywords matching the same themes
- text blocks containing years, founders, launch/acquisition verbs, or identity/logo terms

Primary tool:

- `crawl4ai` for bounded deep crawl after `official_home` is known

### 3. Claim Extraction Layer

Facts should be represented as normalized claims instead of only raw summaries.

Each claim should include:

- `claim_id`
- `brand_id`
- `field_name`
- `value`
- `normalized_value`
- `claim_type`
- `source_url`
- `source_type`
- `source_tier`
- `confidence`
- `evidence_text`
- `evidence_locator`
- `extracted_at_utc`

Initial supported claim types:

- `founding_year`
- `founder`
- `official_website`
- `wikipedia_title`
- `acquisition_by`
- `parent_company`
- `logo_history_source`
- `origin_summary`
- `mission_summary`
- `timeline_event`

### 4. Verification Layer

Every new claim is checked against current verified knowledge.

Claim outcomes:

- `supports_verified`
  The claim agrees with existing verified information.
- `new_candidate`
  No verified value exists yet for that field.
- `conflicts_with_verified`
  The claim disagrees with the current verified value.
- `duplicate_candidate`
  The claim repeats an existing candidate without adding new support.

Promotion rules:

- `official`, `wikidata`, and high-quality `wikipedia` claims may promote directly when the field is empty and the claim passes normalization checks
- lower-tier claims should first land in `candidate_claims`
- a candidate can be promoted when supported by a second independent trusted source, or by manual approval
- conflicting claims never overwrite verified fields automatically

### 5. Reviewer Layer

Reviewer outputs should become the place where breadth turns into safe progress.

Each brand review packet should surface:

- current verified facts
- pending candidate claims
- conflicts grouped by field
- missing high-value fields
- crawl coverage summary
- recommended manual actions

## Data Model

New per-brand outputs:

- `verified_claims.json`
- `candidate_claims.json`
- `conflicts.json`
- `crawl_packets.json`
- `crawl_summary.json`

Existing outputs remain:

- `brand_profile.json`
- `brand_narrative.json`
- `evidence.json`
- `review_packet.json`

### verified_claims.json

Stores the current best accepted claims for each field.

### candidate_claims.json

Stores non-conflicting but not-yet-promoted claims.

Suggested statuses:

- `pending`
- `supported`
- `promoted`
- `rejected`

### conflicts.json

Stores field-level conflicts with both sides visible:

- verified value
- conflicting value
- source metadata
- suggested resolution path

### crawl_packets.json

Stores the retained outputs of the official multi-level crawl:

- page url
- crawl depth
- page title
- headings
- summary
- extracted claims
- timeline candidates

## Data Flow

1. Build ranked URL candidates and select source roles.
2. Use selected `official_home` as the crawl root.
3. Run bounded official-site crawl with `crawl4ai`.
4. Convert retained pages into crawl packets.
5. Extract normalized claims from crawl packets and selected sources.
6. Compare each claim against `verified_claims`.
7. Route each claim into:
   - verified support
   - candidate claims
   - conflicts
8. Rebuild narrative and review outputs from the layered claim store.
9. If `Logo_v1` deep fetch is available, merge its trusted outputs into the same verification layer rather than bypassing it.

## Conflict Rules

Conflicts should be determined per field family.

### Scalar fields

Examples:

- `founding_year`
- `parent_company`
- `wikipedia_title`

Rule:

- normalize both values
- if normalized values differ, create a conflict

### List fields

Examples:

- `founder`
- `official_website`

Rule:

- compare normalized set membership
- add non-overlapping values as candidates
- mark exact incompatible values as conflicts when the field is expected to be authoritative

### Narrative fields

Examples:

- `origin_summary`
- `mission_summary`

Rule:

- do not overwrite verified text with a new free-text block automatically
- store the new text as a candidate narrative claim
- use reviewer packet and future synthesis logic to decide promotion

### Timeline fields

Rule:

- normalize by `year + event_type + short title`
- if a new event is not already present, add it as a candidate event
- if the same year has materially different descriptions, keep both and flag as potential conflict

## crawl4ai Integration

`crawl4ai` should be inserted after `official_home` selection, not before global candidate retrieval.

Why:

- open-web entry discovery still needs external search and lightweight heuristics
- `crawl4ai` is best used once a trustworthy crawl root is known
- this keeps cost and noise bounded while still enabling rich multi-level crawling

Planned integration pattern:

- selected `official_home` -> `crawl4ai` deep crawl
- retain only pages that pass domain, theme, and content filters
- transform retained results into crawl packets

## Error Handling

The new flow must degrade gracefully.

If official crawl fails:

- keep current shallow source-packet behavior
- emit a crawl failure note in `review_packet`
- do not fail the whole brand unless no useful sources remain

If extracted claims are low quality:

- keep them in `candidate_claims` only if they pass minimal parsing
- otherwise drop them and record why in crawl summary

If a wrong Wikipedia page slips through:

- do not let it silently overwrite verified identity fields
- place the mismatch into `conflicts` or review flags

## Testing

Verification should include:

- unit tests for claim normalization and conflict detection
- unit tests for scalar, list, and timeline comparison rules
- unit tests for promotion rules
- integration run on `Nike, Inc.`
- explicit inspection of hard cases such as `RTFKT` and `Nike Vision`

Success criteria:

- more official context pages are captured than the current shallow pipeline
- `partial` brands gain richer review packets
- conflicting identity facts no longer silently drive final outputs
- verified outputs remain stable for already-good brands

## Implementation Order

1. Add claim models and storage files
2. Add comparison and routing logic
3. Add official multi-level crawl module using `crawl4ai`
4. Feed crawl packets into claim extraction
5. Rebuild review packet around layered claims
6. Merge `Logo_v1` outputs through the verification layer
7. Re-run Nike company pipeline and inspect hard cases

## Recommendation

Proceed with this slice before broader open-web crawling changes.

It gives the project a safer foundation:

- richer coverage
- bounded crawl breadth
- explicit conflict handling
- cleaner manual review

That foundation is what will let future broader discovery stay useful instead of noisy.
