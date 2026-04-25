# Logo_v2 Schema Draft

`Logo_v2` is built around a company-centric brand knowledge base rather than a
single-brand export.

## Core entities

### 1. `company_entity`

The legal or organizational parent, such as `Nike, Inc.`.

Suggested fields:

- `company_id`
- `canonical_name`
- `display_name`
- `aliases`
- `founded`
- `headquarters`
- `official_websites`
- `wikidata_id`
- `wikipedia_title`
- `company_summary`
- `review`

### 2. `brand_entity`

A brand, sub-brand, endorsed brand, house brand, or historically important
brand that belongs to or is associated with the company.

Suggested fields:

- `brand_id`
- `company_id`
- `canonical_name`
- `display_name`
- `aliases`
- `brand_type`
- `brand_status`
- `region_scope`
- `official_websites`
- `summary`
- `review`

### 3. `brand_relationship`

Stores the graph edges between company and brand entities, or between brands.

Suggested fields:

- `relationship_id`
- `source_entity_id`
- `target_entity_id`
- `relationship_type`
- `confidence`
- `status`
- `source_refs`

Recommended `relationship_type` vocabulary:

- `owns_brand`
- `sub_brand_of`
- `endorsed_brand_of`
- `acquired_brand_of`
- `legacy_brand_of`
- `product_line_of`
- `ambiguous_association`

### 4. `brand_narrative`

This is where the v2 system captures what the user called:

- historical context
- founding purpose
- brand creation intent

Suggested fields:

- `brand_id`
- `origin_story_summary`
- `founding_purpose_summary`
- `mission_or_positioning_summary`
- `history_timeline`
- `key_milestones`
- `review`

### 5. `logo_variant`

Mostly inherited from v1, but now stored per brand instead of treating the
company as the only unit.

Suggested fields:

- `logo_variant_id`
- `brand_id`
- `variant_name`
- `period`
- `visual_definition`
- `semantics`
- `assets`
- `relations`
- `review`

### 6. `source_document`

Canonical source objects for crawled pages and files.

Suggested fields:

- `source_id`
- `url`
- `source_type`
- `source_modality`
- `trust_policy`
- `title`
- `language_hint`
- `retrieved_at_utc`
- `local_path`
- `content_digest`

### 7. `evidence_record`

Field-level evidence, which is required if the long-term goal is high-confidence
query answering from a brand knowledge base.

Suggested fields:

- `evidence_id`
- `entity_type`
- `entity_id`
- `field_path`
- `claim_text`
- `source_id`
- `evidence_text`
- `evidence_locator`
- `confidence`
- `verification_status`

## Suggested storage layout

```text
data/companies/{company_id}/
  company.json
  brand_registry.json
  relationships.json
  crawl_manifest.json
  brands/
    {brand_id}/
      brand_profile.json
      brand_narrative.json
      logo_variants.json
      evidence.json
      assets/
      sources/
```

## Example: company seed

```json
{
  "company_name": "Nike, Inc.",
  "company_id": "nike_inc",
  "wikidata_id": "Q483915",
  "wikipedia_title": "Nike,_Inc.",
  "official_websites": ["https://www.nike.com/"],
  "priority_brands": ["Nike", "Jordan", "Converse"]
}
```

## Example: brand registry item

```json
{
  "brand_id": "jordan",
  "company_id": "nike_inc",
  "canonical_name": "Jordan Brand",
  "display_name": "Jordan",
  "brand_type": "sub_brand",
  "status": "candidate",
  "relationship_hint": "endorsed_brand_of",
  "discovery_notes": "Appears as a major brand under Nike corporate materials.",
  "source_refs": []
}
```
