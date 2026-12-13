"""Stage 2 — Chunking. Structure-aware, fact-atomic, small enough for MiniLM's 256-token window.

Facts (expense ratio, exit load, SIP, lock-in, risk, benchmark) are emitted as
atomic chunks so a label can never be separated from its value.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any, Iterable

from app.core.config import get_settings
from app.core.utils import count_tokens, read_json, slugify, split_sentences, write_json, write_jsonl

FACT_PATTERNS: list[tuple[str, str]] = [
    ("expense_ratio", r"expense ratio"),
    ("exit_load", r"exit load"),
    ("stamp_duty", r"stamp duty"),
    ("min_sip", r"minimum sip|min\.? (?:for|imum) sip|sip investment"),
    ("min_lumpsum", r"minimum lumpsum|lumpsum investment"),
    ("lock_in", r"lock[\s-]?in"),
    ("riskometer", r"riskometer|rated [^.]+ risk"),
    ("benchmark", r"benchmark"),
    ("statement", r"capital[- ]gains? statement|account statement|download[^.]+statement"),
    ("fund_manager", r"fund manager|managed by"),
    ("aum", r"asset under management|fund size \(aum\)"),
    ("nav", r"\bnav\b"),
    ("launch_date", r"launched by|made available to investors"),
    ("rating", r"\brating\b"),
]


def infer_fact_type(sentence: str) -> str | None:
    lowered = sentence.lower()
    for fact_type, pattern in FACT_PATTERNS:
        import re

        if re.search(pattern, lowered):
            return fact_type
    return None


def _pack_prose(sentences: list[str], target: int, maximum: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []

    def size(items: Iterable[str]) -> int:
        return count_tokens(" ".join(items))

    for sentence in sentences:
        if size([sentence]) > maximum:
            # Hard-split an over-long sentence on word boundaries.
            words = sentence.split()
            while words:
                piece: list[str] = []
                while words and size(piece + [words[0]]) <= maximum:
                    piece.append(words.pop(0))
                if not piece:  # pragma: no cover - single word longer than cap
                    piece = [words.pop(0)]
                chunks.append(" ".join(piece))
            continue

        if current and size(current + [sentence]) > maximum:
            chunks.append(" ".join(current))
            carry: list[str] = []
            for prev in reversed(current):
                if size([prev] + carry + [sentence]) > overlap + size([sentence]):
                    break
                carry.insert(0, prev)
            current = carry

        current.append(sentence)
        if size(current) >= target:
            chunks.append(" ".join(current))
            carry = []
            for prev in reversed(current):
                if size([prev] + carry) > overlap:
                    break
                carry.insert(0, prev)
            current = carry

    if current:
        joined = " ".join(current)
        if chunks and count_tokens(joined) < overlap:
            chunks[-1] = f"{chunks[-1]} {joined}".strip()
        else:
            chunks.append(joined)
    return chunks


def chunk_document(doc: dict[str, Any], settings: Any) -> list[dict[str, Any]]:
    source_id = doc["source_id"]
    scheme = doc.get("scheme") or "HDFC Mutual Fund"
    chunks: list[dict[str, Any]] = []
    seen_text: set[str] = set()
    ordinal = 0

    for section in doc["sections"]:
        heading = section["heading"]
        sentences = split_sentences(section["text"])
        atoms = [s for s in sentences if infer_fact_type(s)]
        prose = [s for s in sentences if not infer_fact_type(s)]

        def emit(text: str, *, is_atom: bool, fact_type: str | None) -> None:
            nonlocal ordinal
            key = text.lower().strip()
            if key in seen_text:
                return
            seen_text.add(key)
            header = f"{scheme} · {heading}"
            if fact_type:
                header += f" · {fact_type.replace('_', ' ')}"
            document = f"{header}\n{text}".strip()
            tokens = count_tokens(document)
            if not is_atom and tokens < settings.chunk_min_tokens:
                # merge stub later; skip only if it carries no fact
                pass
            chunks.append(
                {
                    "chunk_id": f"{source_id}::{slugify(heading)}::{ordinal:03d}",
                    "document": document,
                    "source_id": source_id,
                    "url": doc["url"],
                    "title": doc["title"],
                    "scheme": doc.get("scheme"),
                    "category": doc.get("category"),
                    "doc_type": doc["doc_type"],
                    "section": heading,
                    "fact_type": fact_type,
                    "fetched_at": doc["fetched_at"],
                    "content_hash": doc["content_hash"],
                    "token_count": tokens,
                    "corpus_version": "unset",
                    "is_fact_atom": is_atom,
                }
            )
            ordinal += 1

        for sentence in atoms:
            emit(sentence, is_atom=True, fact_type=infer_fact_type(sentence))

        if prose:
            for packed in _pack_prose(
                prose,
                settings.chunk_target_tokens,
                settings.chunk_max_tokens,
                settings.chunk_overlap_tokens,
            ):
                if count_tokens(packed) < settings.chunk_min_tokens and not any(
                    infer_fact_type(s) for s in split_sentences(packed)
                ):
                    continue
                emit(packed, is_atom=False, fact_type=None)

    return chunks


def build_chunks() -> dict[str, Any]:
    settings = get_settings()
    settings.ensure_dirs()
    from app.ingest.manifest import load_manifest

    manifest = load_manifest()
    all_chunks: list[dict[str, Any]] = []
    per_source: dict[str, int] = {}
    facts: dict[str, Any] = {}

    for page in manifest.pages:
        path = settings.processed_dir / f"{page.id}.json"
        if not path.exists():
            raise FileNotFoundError(f"missing processed doc for {page.id}; run the loader first")
        doc = read_json(path)
        doc_chunks = chunk_document(doc, settings)
        for chunk in doc_chunks:
            chunk["corpus_version"] = manifest.corpus_version
        all_chunks.extend(doc_chunks)
        per_source[page.id] = len(doc_chunks)
        facts[page.id] = doc.get("facts", {})

    write_jsonl(settings.index_dir / "chunks.jsonl", all_chunks)
    write_json(settings.index_dir / "facts.json", facts)

    tokens = [c["token_count"] for c in all_chunks]
    report = {
        "corpus_version": manifest.corpus_version,
        "total_chunks": len(all_chunks),
        "per_source": per_source,
        "tokens": {
            "min": min(tokens) if tokens else 0,
            "median": int(statistics.median(tokens)) if tokens else 0,
            "max": max(tokens) if tokens else 0,
        },
        "fact_atoms": sum(1 for c in all_chunks if c["is_fact_atom"]),
        "max_token_violations": sum(1 for c in all_chunks if c["token_count"] > settings.chunk_max_tokens),
        "warnings": [],
    }
    write_json(settings.index_dir / "chunk_report.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Chunk processed documents.")
    parser.parse_args()
    report = build_chunks()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
