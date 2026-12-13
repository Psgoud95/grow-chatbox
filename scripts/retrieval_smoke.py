"""Retrieval smoke test (Phase 5 gate). Run: python scripts/retrieval_smoke.py"""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.query_parser import parse_query

QUERIES = [
    "What is the expense ratio of HDFC Mid Cap?",
    "ELSS lock-in period",
    "Minimum SIP for HDFC Large Cap",
    "exit load on HDFC Equity Fund",
    "Who manages HDFC Flexi Cap?",
    "benchmark of hdfc elss",
    "How to download capital gains statement",
    "How many schemes does HDFC Mutual Fund have?",
    "what about the mid cap one?",
    "Who is the RBI governor?",
]


def main() -> None:
    retriever = HybridRetriever()
    lines: list[str] = []
    for query in QUERIES:
        slots = parse_query(query)
        result = retriever.retrieve(slots)
        lines.append(f"Q: {query}")
        lines.append(
            f"  schemes={slots.schemes} fact={slots.fact_types} "
            f"sufficient={result.sufficient} best_sim={result.best_similarity} best_lex={result.best_lexical}"
        )
        for chunk in result.chunks[:4]:
            body = chunk.document.split("\n", 1)[-1]
            lines.append(
                f"   - {chunk.chunk_id} | {chunk.metadata['section']} | "
                f"score={chunk.final_score:.4f} d={chunk.dense_score:.3f} l={chunk.lexical_score:.2f} | {body[:110]}"
            )
        lines.append("")
    output = "\n".join(lines)
    Path("Data/index/retrieval_smoke.txt").write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    main()
