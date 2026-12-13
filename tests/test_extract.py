import json

from app.core.config import get_settings
from app.ingest.extractor import extract_document
from app.ingest.manifest import load_manifest


def _raw(html_name: str) -> str:
    return (get_settings().raw_dir / html_name).read_text(encoding="utf-8", errors="ignore")


def _doc_for(source_id: str) -> dict:
    page = load_manifest().by_id(source_id)
    return extract_document(_raw(f"{source_id}.html"), page, "2026-12-07T00:00:00Z")


def test_extracts_core_scheme_facts():
    doc = _doc_for("hdfc_elss_direct")
    facts = {key: value["value"] for key, value in doc["facts"].items() if isinstance(value, dict)}
    assert facts["expense_ratio_direct"] == "1.18%"
    assert facts["lock_in"] == "3 years"
    assert facts["min_sip"] == "₹500"
    assert facts["exit_load"].lower() == "nil"
    assert facts["benchmark"] == "NIFTY 500 Total Return Index"
    assert facts["riskometer"].lower() == "very high"
    assert facts["stamp_duty"] == "0.005%"


def test_exit_load_does_not_swallow_history_dates():
    facts = _doc_for("hdfc_large_cap_direct")["facts"]
    value = facts["exit_load"]["value"]
    assert value == "1% if redeemed within 1 year"
    assert "2015" not in value


def test_scheme_pages_do_not_publish_amc_launch_date():
    doc = _doc_for("hdfc_mid_cap_direct")
    assert "launch_date" not in doc["facts"]
    text = " ".join(section["text"] for section in doc["sections"])
    assert "10 Dec 1999" not in text


def test_sections_are_clean_text():
    doc = _doc_for("hdfc_mid_cap_direct")
    text = " ".join(section["text"] for section in doc["sections"])
    assert "<a " not in text and "<script" not in text
    assert "groww.in" not in text
    assert "9,33,671" not in text  # AMC AUM must not leak into a scheme page


def test_amc_facts():
    doc = _doc_for("amc_hdfc")
    facts = {key: value["value"] for key, value in doc["facts"].items() if isinstance(value, dict)}
    assert facts["amc_scheme_count"] == "84"
    assert facts["amc_aum"].startswith("₹9,33,671")
    assert "years" in facts["amc_age"]


def test_processed_artifacts_are_committed():
    settings = get_settings()
    for source_id in ("amc_hdfc", "hdfc_large_cap_direct", "hdfc_flexi_cap_direct", "hdfc_elss_direct", "hdfc_mid_cap_direct"):
        path = settings.processed_dir / f"{source_id}.json"
        assert path.exists(), f"missing processed artifact for {source_id}"
        json.loads(path.read_text(encoding="utf-8"))
