# Logo_v3

This branch is the `Logo-v3` snapshot published from the `Logo` GitHub
repository. Checking out `Logo-v3` should give the full v3 workspace directly
at the repository root.

`Logo_v3` is the brand-graph version of the project. It keeps `Logo_v2` as a
stable company-to-brand baseline, then adds a graph layer for:

- company
- parent brand
- owned / former / licensed brands
- sub-brand or division
- product line / franchise
- model family
- logo asset / logo variant

The goal is to support both directions:

- input `Air Max`, `Nike SB`, or `Converse` and resolve the likely parent graph
- input `Nike, Inc.` and expand the company into brands, product lines, model
  families, history, logo assets, and evidence

## Stack

- `crawl4ai` is vendored in this branch at `crawl4ai/`
- `Firecrawl` remains excluded because it is paid
- `Scrapling` is still a planned fallback, not the main path yet

## Key Outputs

Company baseline from v2-compatible pipeline:

```text
data/companies/<company_id>/
```

v3 graph output:

```text
data/graphs/<graph_id>/graph_entities.json
data/graphs/<graph_id>/graph_edges.json
data/graphs/<graph_id>/graph_claims.json
data/graphs/<graph_id>/graph_summary.json
data/graphs/<graph_id>/knowledge_base.json
data/graphs/<graph_id>/entities/<entity_id>/knowledge.json
```

Nike graph dashboard:

```text
data/graphs/nike_inc/dashboard/index.html
```

## Quick Start

Build the v3 graph from the existing Nike company workspace:

```bash
PYTHONPATH=src python -m logo_v3.cli run-graph --seed seeds/nike_graph.json
PYTHONPATH=src python -m logo_v3.cli verify-graph --seed seeds/nike_graph.json
PYTHONPATH=src python -m logo_v3.cli build-knowledge --seed seeds/nike_graph.json
python demo/build_graph_dashboard.py --graph-root data/graphs/nike_inc
```

If the company baseline should be refreshed first:

```bash
PYTHONPATH=src python -m logo_v3.cli run-graph --seed seeds/nike_graph.json --refresh-company --max-brands 8
```

Run tests:

```bash
pytest tests -v
```

## Current Nike Graph

The first v3 Nike graph includes company/brand ownership plus seeded and
candidate product-level entities such as:

- Nike SB
- Nike ACG
- Air Max
- Air Force 1
- Nike Dunk
- Nike Blazer
- Nike Pegasus
- Nike Mercurial
- Nike Free
- Nike React
- Nike CR7
- Air Jordan

Important: series-level nodes are intentionally strict. Wikipedia/reference
support creates candidate knowledge, while only strong official-source support
promotes a node to `verified`.
