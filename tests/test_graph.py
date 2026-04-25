import json

from logo_v3.graph import BrandGraphBuilder, normalize_series_id
from logo_v3.graph_verification import (
    alias_match_score,
    entity_name_supported,
    evaluate_support,
    wikipedia_candidate_title_relevant,
)
from logo_v3.knowledge_pack import KnowledgePackBuilder
from logo_v3.models import CompanySeed


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_normalize_series_aliases():
    assert normalize_series_id("Nike Skateboarding") == "nike_sb"
    assert normalize_series_id("Nike SB") == "nike_sb"
    assert normalize_series_id("Air Force 1") == "air_force_1"


def test_graph_builder_extracts_series_nodes_from_existing_company_workspace(tmp_path):
    repo_root = tmp_path
    company_root = repo_root / "data" / "companies" / "nike_inc"
    write_json(
        company_root / "company.json",
        {
            "company_entity": {
                "canonical_name": "Nike, Inc.",
                "official_websites": ["https://www.nike.com/"],
            }
        },
    )
    write_json(
        company_root / "company_knowledge.json",
        {
            "company_id": "nike_inc",
            "company_name": "Nike, Inc.",
            "brands": [
                {
                    "brand_id": "nike",
                    "display_name": "Nike",
                    "wikidata_id": "Q483915",
                    "wikipedia_title": "Nike,_Inc.",
                    "selected_sources": [{"url": "https://en.wikipedia.org/wiki/Nike,_Inc."}],
                }
            ],
        },
    )
    write_json(
        company_root / "brand_registry.json",
        [
            {
                "brand_id": "nike",
                "display_name": "Nike",
                "brand_type": "priority_brand",
                "relationship_hint": "owns_brand",
            }
        ],
    )
    write_json(
        company_root / "relationships.json",
        [{"target_entity_id": "nike", "relationship_type": "owns_brand"}],
    )
    write_json(
        company_root / "brands" / "nike" / "brand_profile.json",
        {
            "display_name": "Nike",
            "canonical_name": "Nike",
            "wikidata_id": "Q483915",
            "official_websites": ["https://www.nike.com/"],
        },
    )
    write_json(
        company_root / "brands" / "nike" / "brand_narrative.json",
        {
            "origin_story_summary": (
                "Nike markets its products under Nike SB, Nike ACG, Air Force 1, "
                "Nike Dunk and Air Max."
            ),
            "narrative_sources": [{"url": "https://en.wikipedia.org/wiki/Nike,_Inc."}],
        },
    )

    seed = CompanySeed(
        company_name="Nike, Inc.",
        company_id="nike_inc",
        wikidata_id="Q483915",
        official_websites=["https://www.nike.com/"],
    )
    summary = BrandGraphBuilder(repo_root).build_from_company_workspace(seed)
    entity_ids = {item["entity_id"] for item in summary["entities"]}
    edge_pairs = {(item["source_entity_id"], item["target_entity_id"]) for item in summary["edges"]}

    assert {"nike_inc", "nike", "nike_sb", "nike_acg", "air_force_1", "nike_dunk", "air_max"} <= entity_ids
    assert ("nike", "air_max") in edge_pairs
    assert summary["entity_type_counts"]["model_family"] >= 2
    assert summary["relationship_type_counts"]["has_product_line"] >= 1


def test_alias_match_score_handles_compact_names():
    assert alias_match_score("Air Force 1", "Nike Air Force 1 shoes") >= 4
    assert alias_match_score("Nike SB", "Nike Skateboarding and Nike SB") >= 3


def test_entity_name_supported_requires_core_tokens():
    assert entity_name_supported("Nike Golf", "Products. Nike.com") is False
    assert entity_name_supported("Nike Pro", "Products. Nike.com Product Advice") is False
    assert entity_name_supported("Nike Golf", "Nike Golf apparel and shoes") is True
    assert entity_name_supported("Nike SB", "Nike SB skate shoes") is True
    assert entity_name_supported("Air Force 1", "Nike Air Force 1 shoes") is True


def test_evaluate_support_promotes_official_series_source():
    signal = evaluate_support(
        {"entity_id": "air_max", "display_name": "Air Max"},
        "Nike",
        {"relationship_type": "has_product_line"},
        [
            type(
                "Source",
                (),
                {
                    "url": "https://www.nike.com/w/air-max-shoes",
                    "title": "Air Max Shoes. Nike.com",
                    "source_type": "official",
                },
            )()
        ],
        [
            {
                "fetch_status": "ok",
                "text": "Nike Air Max shoes, sneakers and product collection from Nike.",
            }
        ],
    )
    assert signal["verified"] is True
    assert signal["support_level"] == "official"


def test_evaluate_support_does_not_promote_generated_candidate_title():
    signal = evaluate_support(
        {"entity_id": "nike_golf", "display_name": "Nike Golf"},
        "Nike",
        {"relationship_type": "has_product_line"},
        [
            type(
                "Source",
                (),
                {
                    "url": "https://www.nike.com/w/nike-golf",
                    "title": "Nike Golf",
                    "source_type": "official",
                },
            )()
        ],
        [
            {
                "fetch_status": "ok",
                "title": "Products. Nike.com",
                "description": "Find Products at Nike.com. Free delivery and returns.",
                "text": "Products. Nike.com All Products Find a Store Order Status",
            }
        ],
    )
    assert signal["verified"] is False
    assert signal["support_level"] == "none"
    assert signal["evidence_refs"] == []


def test_evaluate_support_keeps_wikipedia_as_candidate_support():
    signal = evaluate_support(
        {"entity_id": "air_max", "display_name": "Air Max"},
        "Nike",
        {"relationship_type": "has_product_line"},
        [
            type(
                "Source",
                (),
                {
                    "url": "https://en.wikipedia.org/wiki/Nike_Air_Max",
                    "title": "Nike Air Max - Wikipedia",
                    "source_type": "wikipedia",
                },
            )()
        ],
        [
            {
                "fetch_status": "ok",
                "title": "Nike Air Max - Wikipedia",
                "text": "Nike Air Max is a line of shoes produced by Nike, Inc.",
            }
        ],
    )
    assert signal["verified"] is False
    assert signal["support_level"] == "wikipedia_candidate"
    assert signal["evidence_refs"] == ["https://en.wikipedia.org/wiki/Nike_Air_Max"]


def test_wikipedia_candidate_title_filter_rejects_semantic_near_miss():
    assert (
        wikipedia_candidate_title_relevant(
            "Air Jordan",
            "Jordan Brand",
            {
                "title": "Air (2023 American film)",
                "url": "https://en.wikipedia.org/wiki/Air_(2023_American_film)",
            },
        )
        is False
    )
    assert (
        wikipedia_candidate_title_relevant(
            "Air Jordan",
            "Jordan Brand",
            {"title": "Air Jordan", "url": "https://en.wikipedia.org/wiki/Air_Jordan"},
        )
        is True
    )


def test_knowledge_pack_links_graph_narrative_timeline_and_sources(tmp_path):
    repo_root = tmp_path
    graph_root = repo_root / "data" / "graphs" / "nike_inc"
    company_brand_root = repo_root / "data" / "companies" / "nike_inc" / "brands" / "nike"
    write_json(
        graph_root / "graph_summary.json",
        {
            "entities": [
                {"entity_id": "nike_inc", "display_name": "Nike, Inc.", "entity_type": "company", "status": "current"},
                {
                    "entity_id": "nike",
                    "display_name": "Nike",
                    "entity_type": "parent_brand",
                    "status": "current",
                    "start_year": 1964,
                    "logo_asset": {"url": "https://example.test/nike.svg"},
                },
                {
                    "entity_id": "air_max",
                    "display_name": "Air Max",
                    "entity_type": "product_franchise",
                    "status": "seeded",
                    "start_year": 1987,
                },
            ],
            "edges": [
                {
                    "edge_id": "nike_inc__is_core_brand_of__nike",
                    "source_entity_id": "nike_inc",
                    "target_entity_id": "nike",
                    "relationship_type": "is_core_brand_of",
                    "start_year": 1964,
                },
                {
                    "edge_id": "nike__has_product_line__air_max",
                    "source_entity_id": "nike",
                    "target_entity_id": "air_max",
                    "relationship_type": "has_product_line",
                    "start_year": 1987,
                },
            ],
            "claims": [
                {
                    "claim_id": "air_max__graph_membership__seed",
                    "entity_id": "air_max",
                    "field_name": "graph_membership",
                    "value": {"parent_id": "nike"},
                    "source_url": None,
                    "status": "seeded",
                    "confidence": 0.72,
                }
            ],
        },
    )
    write_json(
        company_brand_root / "brand_narrative.json",
        {
            "brand_id": "nike",
            "origin_story_summary": "Nike started as Blue Ribbon Sports.",
            "history_timeline": [{"year": 1964, "title": "Founded", "description": "Blue Ribbon Sports was founded."}],
            "narrative_sources": [{"url": "https://en.wikipedia.org/wiki/Nike,_Inc."}],
        },
    )
    write_json(
        graph_root / "entities" / "air_max" / "source_packets.json",
        [
            {
                "url": "https://en.wikipedia.org/wiki/Nike_Air_Max",
                "fetch_status": "ok",
                "title": "Nike Air Max",
                "text": "Nike Air Max is a line of shoes produced by Nike, Inc., with the first model released in 1987.",
            }
        ],
    )
    write_json(
        graph_root / "entities" / "air_max" / "selected_sources.json",
        [{"url": "https://en.wikipedia.org/wiki/Nike_Air_Max", "role": "wikipedia", "source_type": "wikipedia"}],
    )

    seed = CompanySeed(company_name="Nike, Inc.", company_id="nike_inc")
    pack = KnowledgePackBuilder(repo_root).build(seed)
    by_id = {item["entity_id"]: item for item in pack["entities"]}

    assert by_id["nike"]["narrative"]["origin_story_summary"] == "Nike started as Blue Ribbon Sports."
    assert by_id["air_max"]["relationships"]["parents"][0]["entity_id"] == "nike"
    assert by_id["air_max"]["narrative"]["origin_story_summary"]
    assert any(event["year"] == 1987 for event in by_id["air_max"]["timeline"])
    assert (graph_root / "knowledge_base.json").exists()
    assert (graph_root / "entities" / "air_max" / "knowledge.json").exists()
