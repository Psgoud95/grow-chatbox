"""Stage 4 — Hybrid retrieval: dense + BM25, RRF fusion, boosts, MMR."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from rank_bm25 import BM25Okapi

from app.core.chroma_compat import ensure_chroma_importable

ensure_chroma_importable()

from app.core.config import get_settings
from app.core.utils import count_tokens, read_jsonl
from app.retrieval.query_parser import QuerySlots

STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "for",
    "on",
    "in",
    "to",
    "is",
    "are",
    "what",
    "which",
    "how",
    "does",
    "do",
    "and",
    "or",
    "with",
    "this",
    "that",
    "it",
    "fund",
    "scheme",
}


@dataclass
class RetrievedChunk:
    chunk_id: str
    document: str
    metadata: dict[str, Any]
    dense_score: float = 0.0
    lexical_score: float = 0.0
    fused_score: float = 0.0
    final_score: float = 0.0


@dataclass
class RetrievalResult:
    chunks: list[RetrievedChunk] = field(default_factory=list)
    sufficient: bool = False
    best_similarity: float = 0.0
    best_lexical: float = 0.0
    used_filter: bool = False
    filter_fallback: bool = False
    debug: dict[str, Any] = field(default_factory=dict)


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+(?:[.%][0-9]+)?%?", text.lower())
    return [t for t in tokens if t not in STOPWORDS]


class HybridRetriever:
    def __init__(self) -> None:
        settings = get_settings()
        self.settings = settings
        self.chunks = read_jsonl(settings.index_dir / "chunks.jsonl")
        if not self.chunks:
            raise RuntimeError("chunk index missing; run chunking + index build first")
        self.by_id = {c["chunk_id"]: c for c in self.chunks}
        self.corpus_tokens = [tokenize(c["document"]) for c in self.chunks]
        self.bm25 = BM25Okapi(self.corpus_tokens)

        from app.ingest.indexer import get_collection

        self.collection = get_collection()
        if self.collection.count() == 0:
            raise RuntimeError("vector index empty; run `python -m app.ingest.indexer`")

    # ------------------------------------------------------------------
    def _dense(self, query: str, where: dict[str, Any] | None, k: int) -> list[tuple[str, float]]:
        try:
            result = self.collection.query(
                query_texts=[query],
                n_results=k,
                where=where or None,
                include=["distances", "metadatas", "documents"],
            )
        except Exception:  # noqa: BLE001 - empty collection / bad filter
            return []
        ids = result.get("ids", [[]])[0]
        distances = result.get("distances", [[]])[0]
        return [(cid, 1.0 - float(dist)) for cid, dist in zip(ids, distances)]

    def _lexical(self, query: str, k: int) -> list[tuple[str, float]]:
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self.bm25.get_scores(tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [(self.chunks[i]["chunk_id"], float(scores[i])) for i in ranked if scores[i] > 0]

    @staticmethod
    def _rrf(rank_lists: list[list[str]], k: int = 60) -> dict[str, float]:
        fused: dict[str, float] = {}
        for ranking in rank_lists:
            for rank, cid in enumerate(ranking, start=1):
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (k + rank)
        return fused

    def _mmr(self, candidates: list[RetrievedChunk], k: int, lambda_: float) -> list[RetrievedChunk]:
        if not candidates:
            return []
        import numpy as np

        ids = [c.chunk_id for c in candidates]
        stored = self.collection.get(ids=ids, include=["embeddings"])
        vectors = {cid: vec for cid, vec in zip(stored["ids"], stored["embeddings"])}
        best = max(c.fused_score for c in candidates) or 1.0
        selected: list[RetrievedChunk] = []
        pool = candidates[:]

        while pool and len(selected) < k:
            if not selected:
                pick = max(pool, key=lambda c: c.fused_score)
            else:
                selected_vecs = [np.array(vectors[s.chunk_id]) for s in selected if s.chunk_id in vectors]

                def mmr_score(c: RetrievedChunk) -> float:
                    relevance = c.fused_score / best
                    if c.chunk_id not in vectors or not selected_vecs:
                        return relevance
                    vec = np.array(vectors[c.chunk_id])
                    redundancy = max(float(np.dot(vec, sv)) for sv in selected_vecs)
                    return lambda_ * relevance - (1 - lambda_) * redundancy

                pick = max(pool, key=mmr_score)
            selected.append(pick)
            pool.remove(pick)
        return selected

    # ------------------------------------------------------------------
    def retrieve(self, slots: QuerySlots, k: int | None = None) -> RetrievalResult:
        settings = self.settings
        k = k or settings.top_k_final
        query = slots.query
        # An inherited scheme (follow-up) is a real scope, not a hint.
        scope = list(slots.schemes)
        if not scope and slots.inherited_scheme:
            scope = [slots.inherited_scheme]

        where = None
        if scope:
            where = {"source_id": {"$in": scope}} if len(scope) > 1 else {"source_id": scope[0]}

        dense: list[tuple[str, float]] = []
        used_filter = False
        fallback = False
        if where:
            dense = self._dense(query, where, settings.top_k_dense)
            used_filter = bool(dense)
        dense_all = self._dense(query, None, settings.top_k_dense)
        if where and not dense:
            fallback = True
        # Always keep unfiltered candidates in the pool; boosts decide.
        dense_map: dict[str, float] = {}
        for cid, score in dense_all + dense:
            dense_map[cid] = max(dense_map.get(cid, 0.0), score)

        lexical = self._lexical(query, settings.top_k_lexical)
        lexical_map = dict(lexical)

        dense_rank = [cid for cid, _ in sorted(dense_map.items(), key=lambda kv: kv[1], reverse=True)]
        lexical_rank = [cid for cid, _ in lexical]
        fused = self._rrf([dense_rank, lexical_rank], k=settings.rrf_k)

        candidates: list[RetrievedChunk] = []
        for cid, fused_score in fused.items():
            raw = self.by_id.get(cid)
            if not raw:
                continue
            meta = {
                "source_id": raw["source_id"],
                "url": raw["url"],
                "title": raw["title"],
                "scheme": raw["scheme"],
                "section": raw["section"],
                "fact_type": raw["fact_type"],
                "fetched_at": raw["fetched_at"],
                "is_fact_atom": raw["is_fact_atom"],
            }
            score = fused_score
            if scope and meta["source_id"] in scope:
                score *= 1.25
            if slots.fact_types and meta["fact_type"] in slots.fact_types:
                score *= 1.20
            if meta["is_fact_atom"]:
                score *= 1.05
            candidates.append(
                RetrievedChunk(
                    chunk_id=cid,
                    document=raw["document"],
                    metadata=meta,
                    dense_score=dense_map.get(cid, 0.0),
                    lexical_score=lexical_map.get(cid, 0.0),
                    fused_score=score,
                    final_score=score,
                )
            )

        candidates.sort(key=lambda c: c.fused_score, reverse=True)

        # A scheme-scoped question must be answered from that scheme's page.
        scoped_out = False
        if scope:
            allowed = set(scope)
            scoped = [c for c in candidates if c.metadata["source_id"] in allowed]
            if scoped:
                candidates = scoped
            else:
                scoped_out = True

        selected = self._mmr(candidates[: max(k * 3, 8)], k, settings.mmr_lambda)
        for c in selected:
            c.final_score = c.fused_score

        best_similarity = max((c.dense_score for c in candidates), default=0.0)
        best_lexical = max((c.lexical_score for c in candidates), default=0.0)

        specific_facts = [f for f in slots.fact_types if f not in {"fund_basics", "amc"}]
        fact_covered = any(c.metadata["fact_type"] in specific_facts for c in selected) or any(
            c.metadata["fact_type"] in specific_facts for c in candidates[:5]
        )

        sufficient = (
            (best_similarity >= settings.min_similarity or best_lexical > 0)
            and not scoped_out
            and bool(selected)
        )
        # A named fact type that nothing in the corpus carries (e.g. statement
        # downloads) must degrade to "not in sources" instead of guessing.
        if specific_facts and not fact_covered and best_lexical == 0:
            sufficient = False

        return RetrievalResult(
            chunks=selected,
            sufficient=sufficient,
            best_similarity=round(best_similarity, 4),
            best_lexical=round(best_lexical, 4),
            used_filter=used_filter,
            filter_fallback=fallback,
            debug={
                "query": query,
                "schemes": scope,
                "fact_types": slots.fact_types,
                "candidates": [
                    {
                        "chunk_id": c.chunk_id,
                        "score": round(c.fused_score, 5),
                        "dense": round(c.dense_score, 4),
                        "lexical": round(c.lexical_score, 3),
                        "scheme": c.metadata["scheme"],
                        "section": c.metadata["section"],
                        "fact_type": c.metadata["fact_type"],
                    }
                    for c in candidates[:8]
                ],
            },
        )


def build_context(chunks: list[RetrievedChunk], budget: int = 1600) -> tuple[str, dict[str, dict[str, Any]]]:
    """Return fenced context blocks + a citation map keyed S1..Sn."""
    blocks: list[str] = []
    citations: dict[str, dict[str, Any]] = {}
    used = 0
    for idx, chunk in enumerate(chunks, start=1):
        tag = f"S{idx}"
        header = f"[{tag}] {chunk.metadata['title']} · {chunk.metadata['section']}"
        body = chunk.document.split("\n", 1)[-1]
        block = f"{header}\n{body}"
        cost = count_tokens(block)
        if used + cost > budget and blocks:
            break
        used += cost
        blocks.append(block)
        citations[tag] = {
            "title": chunk.metadata["title"],
            "url": chunk.metadata["url"],
            "section": chunk.metadata["section"],
            "fetched_at": chunk.metadata["fetched_at"],
            "source_id": chunk.metadata["source_id"],
        }
    return "\n\n".join(blocks), citations


def truncate_for_context(text: str, limit: int = 2400) -> str:
    return text[:limit]
