from pathlib import Path

from logo_v2.claims import (
    build_review_packet_from_layers,
    compare_claim_against_verified,
    extract_claims_from_packet,
    extract_claims_from_v1_brand_record,
    first_claim_value,
    normalize_claim_value,
    route_claim,
    route_claims,
    timeline_claims_to_events,
)
from logo_v2.storage import ensure_brand_layout, ensure_company_layout


def test_normalize_founding_year_string():
    assert normalize_claim_value("founding_year", "Founded in 1984") == 1984


def test_missing_value_normalizes_to_none():
    assert normalize_claim_value("official_website", None) is None


def test_official_websites_plural_normalization_canonicalizes_each_url():
    assert normalize_claim_value(
        "official_websites",
        ["https://EXAMPLE.com/", None, "   "],
    ) == ["https://example.com"]


def test_official_websites_plural_normalization_wraps_bare_string_in_list():
    assert normalize_claim_value(
        "official_websites",
        "https://EXAMPLE.com/",
    ) == ["https://example.com"]


def test_official_website_normalization_canonicalizes_equivalent_urls():
    assert (
        normalize_claim_value(
            "official_website",
            "https://EXAMPLE.com/path/?utm_source=newsletter#section",
        )
        == "https://example.com/path"
    )


def test_official_website_normalization_accepts_bare_domain():
    assert normalize_claim_value("official_website", "example.com") == "https://example.com"


def test_scalar_support_detected():
    verified = {"field_name": "founding_year", "normalized_value": 1984}
    incoming = {"field_name": "founding_year", "normalized_value": 1984}
    outcome = compare_claim_against_verified(incoming, verified)
    assert outcome == "supports_verified"


def test_scalar_conflict_detected():
    verified = {"field_name": "founding_year", "normalized_value": 1984}
    incoming = {"field_name": "founding_year", "normalized_value": 1985}
    outcome = compare_claim_against_verified(incoming, verified)
    assert outcome == "conflicts_with_verified"


def test_mismatched_field_names_are_not_compared_as_support():
    verified = {"field_name": "founding_year", "normalized_value": 1984}
    incoming = {"field_name": "official_website", "normalized_value": 1984}
    outcome = compare_claim_against_verified(incoming, verified)
    assert outcome == "mismatched_field"


def test_incomplete_claim_returns_controlled_result():
    verified = {"field_name": "founding_year", "normalized_value": 1984}
    incoming = {"field_name": "founding_year"}
    outcome = compare_claim_against_verified(incoming, verified)
    assert outcome == "incomplete_claim"


def test_website_list_comparison_is_order_insensitive():
    verified = {
        "field_name": "official_websites",
        "normalized_value": ["https://example.com", "https://example.com/about"],
    }
    incoming = {
        "field_name": "official_websites",
        "normalized_value": ["https://example.com/about", "https://example.com"],
    }
    outcome = compare_claim_against_verified(incoming, verified)
    assert outcome == "supports_verified"


def test_website_list_duplicates_do_not_create_conflicts():
    verified = {
        "field_name": "official_websites",
        "normalized_value": ["https://example.com"],
    }
    incoming = {
        "field_name": "official_websites",
        "normalized_value": ["https://example.com", "https://example.com/"],
    }
    outcome = compare_claim_against_verified(incoming, verified)
    assert outcome == "supports_verified"


def test_storage_layout_sanitizes_company_and_brand_ids(tmp_path: Path):
    company_layout = ensure_company_layout(tmp_path, "../../Company ID!")
    brand_layout = ensure_brand_layout(company_layout["brands_root"], "../Brand Name?")

    assert company_layout["company_root"] == tmp_path / "company_id"
    assert brand_layout["brand_root"] == company_layout["brands_root"] / "brand_name"


def test_new_candidate_when_verified_missing():
    incoming = {"field_name": "official_website", "normalized_value": "https://rtfkt.com"}
    assert route_claim(incoming, None, []) == "new_candidate"


def test_duplicate_candidate_when_same_pending_exists():
    incoming = {"field_name": "official_website", "normalized_value": "https://rtfkt.com"}
    candidates = [{"field_name": "official_website", "normalized_value": "https://rtfkt.com"}]
    assert route_claim(incoming, None, candidates) == "duplicate_candidate"


def test_route_new_review_claim_into_candidates():
    incoming = {
        "brand_id": "rtfkt",
        "field_name": "origin_summary",
        "value": "Digital fashion brand.",
        "normalized_value": "Digital fashion brand.",
        "source_tier": "review",
    }
    routed = route_claims([incoming], [], [])
    assert routed["verified_claims"] == []
    assert routed["candidate_claims"][0]["field_name"] == "origin_summary"
    assert routed["conflicts"] == []


def test_route_official_empty_field_into_verified():
    incoming = {
        "brand_id": "rtfkt",
        "field_name": "official_website",
        "value": "rtfkt.com",
        "normalized_value": "https://rtfkt.com",
        "source_tier": "official",
    }
    routed = route_claims([incoming], [], [])
    assert routed["verified_claims"][0]["field_name"] == "official_website"
    assert routed["candidate_claims"] == []


def test_route_conflict_against_verified():
    verified = [
        {
            "brand_id": "rtfkt",
            "field_name": "wikipedia_title",
            "value": "RTFKT",
            "normalized_value": "rtfkt",
            "source_url": "https://example.com/verified",
        }
    ]
    incoming = {
        "brand_id": "rtfkt",
        "field_name": "wikipedia_title",
        "value": "Nike, Inc.",
        "normalized_value": "nike, inc.",
        "source_url": "https://en.wikipedia.org/wiki/Nike,_Inc.",
        "source_tier": "review",
    }
    routed = route_claims([incoming], verified, [])
    assert routed["conflicts"][0]["field_name"] == "wikipedia_title"


def test_extract_founding_year_claim_from_packet():
    packet = {
        "url": "https://example.com/about",
        "source_type": "official",
        "title": "About",
        "summary": "The brand was founded in 1984 by Jane Doe.",
    }
    claims = extract_claims_from_packet("brand_x", packet)
    assert any(claim["field_name"] == "founding_year" for claim in claims)


def test_v1_timeline_import_becomes_verified_claims():
    brand_record = {"timeline_events": [{"year": 1984, "title": "Brand launch"}]}
    claims = extract_claims_from_v1_brand_record("brand_x", brand_record)
    assert claims[0]["source_tier"] == "verified_seed"


def test_review_packet_includes_conflicts_and_candidates():
    review_packet = build_review_packet_from_layers(
        verified_claims=[{"field_name": "founding_year", "value": 1984}],
        candidate_claims=[{"field_name": "mission_summary", "value": "Built for athletes."}],
        conflicts=[{"field_name": "wikipedia_title", "conflicting_value": "Nike, Inc."}],
    )
    assert review_packet["verified_facts"][0]["field_name"] == "founding_year"
    assert review_packet["conflicts"][0]["field_name"] == "wikipedia_title"


def test_layered_claim_helpers_return_narrative_and_timeline_values():
    verified = [{"field_name": "origin_summary", "value": "Verified origin"}]
    candidates = [
        {"field_name": "timeline_event", "value": {"year": 1984, "title": "Launch"}},
        {"field_name": "timeline_event", "value": {"year": 1984, "title": "Launch"}},
    ]
    assert first_claim_value(candidates, verified, "origin_summary") == "Verified origin"
    assert timeline_claims_to_events(verified, candidates) == [{"year": 1984, "title": "Launch"}]
