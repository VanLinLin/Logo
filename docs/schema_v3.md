# Logo_v3 Graph Schema

`Logo_v3` uses a graph as the canonical layer. A company-to-brand baseline is
still useful, but the long-term KB needs entities and relationships at multiple
brand depths.

## Entity Types

- `company`: legal or organizational parent, e.g. `Nike, Inc.`
- `parent_brand`: core consumer-facing brand, e.g. `Nike`
- `owned_brand`: currently owned brand, e.g. `Converse`
- `former_owned_brand`: historically owned brand, e.g. `Umbro`
- `licensed_product_line`: licensed line, e.g. `Nike Vision`
- `sub_brand`: business/market sub-brand, e.g. `Nike SB`
- `product_line`: broad product line, e.g. `Nike Pro`
- `product_franchise`: long-running franchise, e.g. `Air Max`
- `model_family`: shoe/model family, e.g. `Air Force 1`
- `technology_or_model_family`: technology-led or ambiguous family, e.g. `Nike React`
- `logo_variant`: logo mark/version tied to an entity and time period

## Relationship Types

- `owns_brand`
- `formerly_owned_brand`
- `is_core_brand_of`
- `licenses_brand_line`
- `has_sub_brand`
- `has_product_line`
- `has_model_family`
- `has_logo_variant`
- `alias_of`
- `candidate_parent_of`

## Core Files

```text
data/graphs/{graph_id}/
  graph_entities.json
  graph_edges.json
  graph_claims.json
  graph_summary.json
  dashboard/
    index.html
    payload.json
```

## Graph Entity

```json
{
  "entity_id": "air_max",
  "display_name": "Air Max",
  "entity_type": "product_franchise",
  "status": "seeded",
  "ultimate_parent_id": "nike_inc",
  "start_year": 1987,
  "end_year": null,
  "confidence": 0.72,
  "evidence_refs": ["https://en.wikipedia.org/wiki/Nike,_Inc."]
}
```

## Graph Edge

```json
{
  "edge_id": "nike__has_product_line__air_max",
  "source_entity_id": "nike",
  "target_entity_id": "air_max",
  "relationship_type": "has_product_line",
  "status": "seeded",
  "confidence": 0.72
}
```

## Trust Rule

Graph discovery is allowed to be broad, but graph truth is layered:

- `verified`: supported by strong source evidence
- `seeded`: intentionally supplied by user/project seed
- `candidate`: discovered from text/search, needs review
- `conflict`: contradicts verified graph data

LLM/search should generate candidates, not final truth.
