import json

from app.core.config import get_settings
from app.core.utils import count_tokens
from app.ingest.chunker import infer_fact_type


def _chunks() -> list[dict]:
    path = get_settings().index_dir / "chunks.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_chunk_count_and_ids():
    chunks = _chunks()
    assert 40 <= len(chunks) <= 80
    ids = [chunk["chunk_id"] for chunk in chunks]
    assert len(ids) == len(set(ids))
    assert all("::" in chunk_id for chunk_id in ids)


def test_no_chunk_exceeds_token_budget():
    for chunk in _chunks():
        assert count_tokens(chunk["document"]) <= 240, chunk["chunk_id"]


def test_fact_atoms_carry_a_label():
    for chunk in _chunks():
        if chunk["is_fact_atom"]:
            assert infer_fact_type(chunk["document"]) is not None, chunk["chunk_id"]


def test_elss_lock_in_appears_once():
    hits = [chunk for chunk in _chunks() if "3Y Lock-in" in chunk["document"]]
    assert len(hits) == 1
    assert hits[0]["source_id"] == "hdfc_elss_direct"


def test_chunk_qa_report_is_clean():
    report = json.loads((get_settings().index_dir / "chunk_qa_report.json").read_text(encoding="utf-8"))
    assert report["split_fact_violations"] == 0
    assert report["orphan_value_chunks"] == 0
    assert report["max_tokens"] <= 240
