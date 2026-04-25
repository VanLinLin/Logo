# Logo_v2 Architecture

## Design goal

Build a query-ready brand knowledge base that starts at the company level and
expands into brands, narratives, logos, and evidence.

## Main differences from v1

`Logo_v1`

- starts from one brand
- outputs one brand-core schema record
- focuses on logo history plus basic brand facts

`Logo_v2`

- starts from one company
- discovers many brands and sub-brands
- stores relationship edges
- stores field-level evidence
- treats logo extraction as one module inside a larger knowledge system

## Proposed pipeline

### Stage A. Company intake

Input:

- company name
- optional Wikidata / Wikipedia / official sites

Output:

- normalized `company_entity`
- crawl manifest seed

### Stage B. Brand family registry discovery

Primary goal:

- discover every relevant brand or sub-brand under the company

Likely source types:

- official company site
- corporate about pages
- brand portfolio pages
- annual reports
- investor relations
- Wikipedia / Wikidata
- trusted reference pages

Output:

- `brand_registry.json`
- `relationships.json`

### Stage C. Brand deep-research loop

For each discovered brand:

- identify official brand pages
- gather history pages
- gather origin / mission / founding-purpose text
- gather logo history pages and official brand assets

Output:

- `brand_profile.json`
- `brand_narrative.json`
- `logo_variants.json`
- `evidence.json`

### Stage D. Review and trust calibration

Every important field should preserve:

- source URL
- supporting excerpt
- source type
- confidence
- verification status

## Crawler strategy

### Primary: `crawl4ai`

Use for:

- markdown conversion
- adaptive crawling
- structured extraction
- query-driven site exploration
- knowledge base export

### Fallback: `Scrapling`

Use only when:

- official pages are very JS-heavy
- selectors are unstable
- session persistence is required
- stealth / anti-bot handling is needed

This keeps the mainline simple while still giving us an escape hatch for hard
sites.

## Reuse from v1

Good candidates to reuse later:

- Wikidata lookup patterns
- search query templates
- trust policy ideas
- logo variant normalization logic
- image validation patterns
- demo generation ideas

Not recommended to copy directly as-is:

- the single-file monolith structure
- brand-only assumptions in output schema
- v1 storage layout that mixes stable baseline and experiments together
