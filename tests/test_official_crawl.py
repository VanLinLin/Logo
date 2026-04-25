from logo_v2.official_crawl import build_crawl_packet, should_keep_official_page


def test_keep_about_page():
    assert should_keep_official_page("https://example.com/about", "About Us", ["Our Story"]) is True


def test_drop_careers_page():
    assert should_keep_official_page("https://example.com/careers", "Careers", ["Join Us"]) is False


def test_build_crawl_packet_from_result():
    result = {
        "url": "https://example.com/about",
        "title": "About",
        "headings": ["Our Story"],
        "summary": "Founded in 1984.",
        "paragraphs": ["Founded in 1984."],
    }
    packet = build_crawl_packet(result, depth=1)
    assert packet["url"] == "https://example.com/about"
    assert packet["depth"] == 1
    assert packet["source_type"] == "official"
