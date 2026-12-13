from app.ingest.manifest import is_allowed, normalize_url, resolve_scheme
from app.retrieval.query_parser import parse_query


def test_exactly_five_pages(manifest):
    assert len(manifest.pages) == 5
    assert len(manifest.scheme_pages()) == 4
    assert manifest.by_id("amc_hdfc").doc_type == "amc"


def test_urls_are_unique_and_https(manifest):
    urls = [normalize_url(page.url) for page in manifest.pages]
    assert len(urls) == len(set(urls))
    assert all(url.startswith("https://groww.in/mutual-funds/") for url in urls)


def test_allow_list_rejects_other_scheme_pages(manifest):
    assert not is_allowed("https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth", manifest)
    assert is_allowed("https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth/", manifest)


def test_legacy_alias_resolves_to_flexi_cap(manifest):
    source_id, alias = resolve_scheme("exit load on HDFC Equity Fund", manifest)
    assert source_id == "hdfc_flexi_cap_direct"
    assert alias


def test_query_parser_finds_scheme_and_fact():
    slots = parse_query("What is the exit load on HDFC Equity Fund?")
    assert slots.schemes == ["hdfc_flexi_cap_direct"]
    assert "exit_load" in slots.fact_types


def test_alias_does_not_match_unrelated_scheme():
    slots = parse_query("What is the expense ratio of HDFC Small Cap Fund?")
    assert slots.schemes == []
