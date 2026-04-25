# Logo_v3 Architecture

## Goal

Move from `company -> brands` to a query-ready brand graph:

```text
Company
  -> Parent Brand
    -> Sub-brand / Division
      -> Product Line / Franchise
        -> Model Family
          -> Logo Variant
```

## Why This Split Exists

`Logo_v2` remains the stable baseline for company-level brand discovery and
deep per-brand crawling. `Logo_v3` reuses that output but adds graph discovery,
reverse lookup, and multi-level taxonomy.

## Pipeline

1. `run-company` keeps the v2-compatible company baseline available.
2. `run-graph` reads the company workspace and builds graph entities/edges.
3. Existing narratives and claims are mined for product-line candidates.
4. Seeded product lines are added as candidate/seeded nodes.
5. The dashboard renders parent-child graph rows for quick inspection.

## Current Important Limitation

Series-level nodes are not yet fully verified. They are a graph expansion layer
designed for human review and future official-source crawling. A later pass
should crawl official product pages and promote only supported claims to
`verified`.

## Commands

```bash
cd /mnt/disk8t/Logo_v3
PYTHONPATH=src python -m logo_v3.cli run-graph --seed seeds/nike_graph.json
python demo/build_graph_dashboard.py --graph-root data/graphs/nike_inc
```
