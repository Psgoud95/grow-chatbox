"""Chunk QA: enforces the gates from Implementation.md Phase 3 (M2)."""

from __future__ import annotations

import argparse
import json
import re

from app.core.config import get_settings
from app.core.utils import read_jsonl

LABEL_FOR_TYPE = {
    "expense_ratio": r"expense ratio",
    "exit_load": r"exit load",
    "stamp_duty": r"stamp duty",
    "min_sip": r"sip",
    "min_lumpsum": r"lumpsum",
    "lock_in": r"lock[\s-]?in",
    "riskometer": r"risk",
    "benchmark": r"benchmark",
    "statement": r"statement",
    "fund_manager": r"fund manager",
    "aum": r"aum|fund size",
    "nav": r"nav",
    "launch_date": r"launch|made available",
    "rating": r"rating",
}

VALUE_ONLY = re.compile(r"^(?:₹|rs\.?\s*)?[\d,.]+(?:\s*(?:%|cr|crore|years?|yrs?))?\s*(?:\.|$)", re.I)


def run() -> dict:
    settings = get_settings()
    chunks = read_jsonl(settings.index_dir / "chunks.jsonl")
    violations: list[str] = []
    orphans: list[str] = []

    for chunk in chunks:
        text = chunk["document"].split("\n", 1)[-1].strip()
        if chunk["token_count"] > settings.chunk_max_tokens:
            violations.append(f"{chunk['chunk_id']}: {chunk['token_count']} tokens > {settings.chunk_max_tokens}")

        fact_type = chunk.get("fact_type")
        if chunk["is_fact_atom"] and fact_type:
            pattern = LABEL_FOR_TYPE.get(fact_type)
            if pattern and not re.search(pattern, text, re.I):
                violations.append(f"{chunk['chunk_id']}: fact atom missing label '{fact_type}'")

        # A chunk that begins with a bare value is almost always a split fact.
        if VALUE_ONLY.match(text) and not chunk["is_fact_atom"]:
            orphans.append(f"{chunk['chunk_id']}: starts with a value -> {text[:60]!r}")

    report = {
        "total_chunks": len(chunks),
        "split_fact_violations": len(violations),
        "orphan_value_chunks": len(orphans),
        "max_tokens": max((c["token_count"] for c in chunks), default=0),
        "violations": violations[:20],
        "orphans": orphans[:20],
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate chunks before embedding.")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    report = run()
    settings = get_settings()
    out = settings.index_dir / "chunk_qa_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if report["split_fact_violations"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
