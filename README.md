# Logo_v2

This branch is the `Logo-v2` snapshot published from the `Logo` GitHub
repository. Checking out `Logo-v2` should give the full v2 workspace directly
at the repository root.

`Logo_v2` is the next-stage workspace for building a brand knowledge base at the
`company -> brand family -> narrative -> logo -> evidence` level.

This version is intentionally separate from `Logo_v1`
because the core unit is no longer a single brand record. In v2, the system is
designed to start from a parent company, discover all relevant brands and
sub-brands, then build evidence-backed knowledge records for each one.

## Why v2 exists

`Logo_v1` is a useful baseline for:

- single-brand schema extraction
- logo history parsing
- brand story demo generation
- discovery experiments with trusted sources

`Logo_v2` goes further. It is built for:

- company-level brand family discovery
- sub-brand and endorsed-brand relationship modeling
- brand founding purpose and historical narrative capture
- evidence-backed field storage for future LLM/VLM querying
- cleaner modular code instead of a single large script

## Current stack choice

- `crawl4ai` is the primary crawl and extraction layer
- `Scrapling` is planned as a fallback layer for hard JS / stealth-heavy sites
- `Firecrawl` is intentionally excluded from the v2 mainline for now

This branch includes a vendored `crawl4ai` directory so the GitHub snapshot is
self-contained:

- `crawl4ai/`

## Directory layout

- `docs/`
  Design notes and v2 schema docs.
- `src/logo_v2/`
  New modular Python package for the v2 pipeline.
- `seeds/`
  Company-level input seeds.
- `data/companies/`
  Canonical company and brand-family knowledge storage.
- `outputs/`
  Ad hoc run outputs and experiments.
- `scripts/`
  Simple entrypoint wrappers.

## Initial v2 flow

Phase 1. Company seed intake

- input company name
- optional Wikidata / Wikipedia / official site seeds

Phase 2. Brand family registry

- discover company-level brand pages
- identify sub-brands, acquired brands, product-line names, and ambiguous names
- normalize a `brand_registry`

Phase 3. Brand deep research

- build one record per brand
- capture founding purpose, history, positioning, logo variants, and sources

Phase 4. Evidence packaging

- save field-level evidence and source metadata
- preserve review status and confidence

Phase 5. Query-ready knowledge export

- JSON records now
- graph / KB exports later

## Quick start

Create a company scaffold from a seed:

```bash
PYTHONPATH=src python -m logo_v2.cli init-company --seed seeds/nike_inc.json
```

Show the planned research tasks for that company:

```bash
PYTHONPATH=src python -m logo_v2.cli plan-company --seed seeds/nike_inc.json
```

## Current status

This repo is currently a scaffold, not a finished crawler.

Already set up:

- v2 directory structure
- company / brand-family schema draft
- reusable Python package skeleton
- company scaffold generator
- crawler backend strategy abstraction

Next recommended build steps:

1. Implement company-level brand registry discovery.
2. Add evidence extraction and source normalization.
3. Reuse selected `Logo_v1` logic for logo history parsing.
4. Add `Scrapling` fallback for JS-heavy official brand pages.
